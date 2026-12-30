from __future__ import annotations

import argparse
import json
import subprocess
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DEFAULT_DB_PATH = Path(__file__).with_name("tasks.json")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_datetime(value: str) -> datetime:
    candidate = value.strip()
    if candidate.endswith("Z"):
        candidate = candidate[:-1] + "+00:00"

    parsed = datetime.fromisoformat(candidate)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def format_datetime(value: str | None) -> str:
    if not value:
        return "-"
    return parse_datetime(value).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")


@dataclass
class Task:
    id: str
    name: str
    command: str
    mode: str
    next_run: str
    interval_seconds: int | None = None
    enabled: bool = True
    last_run: str | None = None
    last_status: int | None = None
    last_output: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Task":
        return cls(**data)


class TaskStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> list[Task]:
        if not self.path.exists():
            return []

        raw = json.loads(self.path.read_text(encoding="utf-8"))
        return [Task.from_dict(item) for item in raw]

    def save(self, tasks: list[Task]) -> None:
        payload = [asdict(task) for task in tasks]
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def create_task(
    name: str,
    command: str,
    run_at: datetime | None,
    interval_seconds: int | None,
) -> Task:
    if run_at and interval_seconds:
        raise ValueError("Choose either a one-time schedule or an interval, not both.")
    if not run_at and not interval_seconds:
        raise ValueError("Provide either --at or --every.")

    next_run = run_at or utc_now()
    mode = "recurring" if interval_seconds else "once"
    return Task(
        id=str(uuid.uuid4())[:8],
        name=name,
        command=command,
        mode=mode,
        next_run=next_run.astimezone(timezone.utc).isoformat(),
        interval_seconds=interval_seconds,
    )


def print_tasks(tasks: list[Task]) -> None:
    if not tasks:
        print("No tasks scheduled.")
        return

    header = f"{'ID':8}  {'Name':20}  {'Mode':10}  {'Next Run':22}  {'Enabled':7}  Command"
    print(header)
    print("-" * len(header))
    for task in tasks:
        print(
            f"{task.id:8}  "
            f"{task.name[:20]:20}  "
            f"{task.mode:10}  "
            f"{format_datetime(task.next_run):22}  "
            f"{str(task.enabled):7}  "
            f"{task.command}"
        )


def run_task(task: Task) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] Running {task.name} ({task.id})")
    completed = subprocess.run(
        task.command,
        capture_output=True,
        text=True,
        shell=True,
    )
    output = (completed.stdout + completed.stderr).strip()
    task.last_run = utc_now().isoformat()
    task.last_status = completed.returncode
    task.last_output = output[-2000:] if output else ""

    if completed.returncode == 0:
        print(f"  Success: {task.command}")
    else:
        print(f"  Failed ({completed.returncode}): {task.command}")

    if output:
        print(f"  Output: {output[:300]}")


def due_tasks(tasks: list[Task]) -> list[Task]:
    now = utc_now()
    ready: list[Task] = []
    for task in tasks:
        if not task.enabled:
            continue
        if parse_datetime(task.next_run) <= now:
            ready.append(task)
    return ready


def advance_task(task: Task) -> bool:
    if task.mode == "once":
        task.enabled = False
        return False

    if not task.interval_seconds:
        raise ValueError(f"Recurring task {task.id} is missing interval_seconds.")

    next_time = parse_datetime(task.next_run)
    now = utc_now()
    while next_time <= now:
        next_time = next_time.timestamp() + task.interval_seconds
        next_time = datetime.fromtimestamp(next_time, tz=timezone.utc)
    task.next_run = next_time.isoformat()
    return True


def command_add(args: argparse.Namespace, store: TaskStore) -> None:
    tasks = store.load()
    raw_command = args.command[1:] if args.command and args.command[0] == "--" else args.command
    command_text = " ".join(raw_command).strip()
    if not command_text:
        raise SystemExit("Provide the command to schedule after --")

    task = create_task(
        name=args.name,
        command=command_text,
        run_at=parse_datetime(args.at) if args.at else None,
        interval_seconds=args.every,
    )
    tasks.append(task)
    store.save(tasks)
    print(f"Added task {task.id} ({task.name})")


def command_list(_: argparse.Namespace, store: TaskStore) -> None:
    print_tasks(store.load())


def command_remove(args: argparse.Namespace, store: TaskStore) -> None:
    tasks = store.load()
    remaining = [task for task in tasks if task.id != args.task_id]
    if len(remaining) == len(tasks):
        raise SystemExit(f"Task {args.task_id} was not found.")
    store.save(remaining)
    print(f"Removed task {args.task_id}")


def command_run(args: argparse.Namespace, store: TaskStore) -> None:
    print("Scheduler started. Press Ctrl+C to stop.")
    try:
        while True:
            tasks = store.load()
            pending = due_tasks(tasks)
            changed = False

            for task in pending:
                run_task(task)
                advance_task(task)
                changed = True

            if changed:
                store.save(tasks)

            time.sleep(args.poll)
    except KeyboardInterrupt:
        print("\nScheduler stopped.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="A small JSON-backed task scheduler.")
    parser.add_argument(
        "--db",
        default=str(DEFAULT_DB_PATH),
        help="Path to the JSON task database.",
    )

    subparsers = parser.add_subparsers(dest="action", required=True)

    add_parser = subparsers.add_parser("add", help="Add a new task.")
    add_parser.add_argument("--name", required=True, help="Task name.")
    add_parser.add_argument(
        "--at",
        help="Run once at an ISO timestamp, for example 2026-04-15T20:30:00-07:00.",
    )
    add_parser.add_argument(
        "--every",
        type=int,
        help="Run repeatedly every N seconds.",
    )
    add_parser.add_argument(
        "command",
        nargs=argparse.REMAINDER,
        help="Command to execute. Place it after -- so it is captured exactly.",
    )

    subparsers.add_parser("list", help="List scheduled tasks.")

    remove_parser = subparsers.add_parser("remove", help="Remove a task.")
    remove_parser.add_argument("task_id", help="Task id to remove.")

    run_parser = subparsers.add_parser("run", help="Run the scheduler loop.")
    run_parser.add_argument(
        "--poll",
        type=int,
        default=5,
        help="Polling interval in seconds while watching for due tasks.",
    )

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    store = TaskStore(Path(args.db))

    if args.action == "add":
        command_add(args, store)
    elif args.action == "list":
        command_list(args, store)
    elif args.action == "remove":
        command_remove(args, store)
    elif args.action == "run":
        command_run(args, store)
    else:
        raise SystemExit(f"Unknown command: {args.action}")


if __name__ == "__main__":
    main()
