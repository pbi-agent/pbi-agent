# pbi-agent schedules run

Run a scheduled task now, in the terminal, without the web app.

## Purpose
Runs the prompt once with the model profile, tools and time limit of the task, prints the answer and saves the run in the history of the task. Use it to try a task, or from the scheduler of the operating system for tasks that must run although `pbi-agent web` is closed.

## Usage
```text
pbi-agent schedules run [--workspace PATH] TASK
```

## Options and arguments
- `--workspace PATH`: absolute path to an existing workspace folder. Defaults to the current workspace.
- `TASK` (required): the task ID, its first characters (at least 4), or its exact name in any case. No match, or several, exits 2.

## Examples
```bash
pbi-agent schedules run "Dependency check"
```

## Workflows
1. Let the operating system run it: save the task with `--disabled`, so that the web app does not run it as well, then call `pbi-agent schedules run ID` in the project folder from cron, launchd or Task Scheduler.

## Related commands
- `pbi-agent schedules show`: the history with this run.
- `pbi-agent run`: run any other prompt.

## Pitfalls
- It works for tasks that are switched off, and does not change when the task runs next.
- Exit codes: 0 done, 1 failed or over the time limit, 2 not started, 130 stopped with Ctrl+C.
- The last line is `session_id=ID`.
