# Python Task Scheduler

This project is a lightweight task scheduler written in Python using only the standard library.

## Features

- Add one-time tasks with an ISO timestamp
- Add recurring tasks that run every N seconds
- Persist tasks in a local JSON file
- List and remove scheduled tasks
- Run a polling scheduler loop from the terminal

## Usage

List tasks:

```powershell
python scheduler.py list
```

Add a recurring task:

```powershell
python scheduler.py add --name "Heartbeat" --every 60 -- powershell -Command "Write-Output tick"
```

Add a one-time task:

```powershell
python scheduler.py add --name "Reminder" --at 2026-04-15T18:30:00-07:00 -- powershell -Command "Write-Output done"
```

Run the scheduler:

```powershell
python scheduler.py run
```

Remove a task:

```powershell
python scheduler.py remove TASK_ID
```

## Notes

- Commands are executed as subprocesses.
- Commands are executed through the system shell so normal PowerShell command strings work.
- Put the scheduled command after `--` so scheduler options and task command arguments do not collide.
- Naive timestamps are treated as UTC.
- Scheduled tasks are stored in `tasks.json` next to the script unless you pass `--db`.
