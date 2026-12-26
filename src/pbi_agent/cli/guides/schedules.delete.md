# pbi-agent schedules delete

Delete a scheduled task and its history.

## Purpose
Removes the task for good. The sessions of its runs stay and can be found with `pbi-agent sessions search`.

## Usage
```text
pbi-agent schedules delete [--workspace PATH] TASK
```

## Options and arguments
- `--workspace PATH`: absolute path to an existing workspace folder. Defaults to the current workspace.
- `TASK` (required): the task ID, its first characters (at least 4), or its exact name in any case. No match, or several, exits 2.

## Examples
```bash
pbi-agent schedules delete "Dependency check"
```

## Workflows
1. To stop a task but keep its history, use `pbi-agent schedules update TASK --disable` instead.

## Related commands
- `pbi-agent schedules update`: switch a task off.

## Pitfalls
- It does not ask first and cannot be undone.
- A task that works right now is not deleted (exit 2). Stop it first.
