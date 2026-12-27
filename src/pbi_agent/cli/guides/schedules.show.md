# pbi-agent schedules show

Show a scheduled task and its latest runs.

## Purpose
Prints the settings of a task and its history with the status, the session and the result of each run.

## Usage
```text
pbi-agent schedules show [--workspace PATH] [--limit LIMIT] [--json] TASK
```

## Options and arguments
- `--workspace PATH`: absolute path to an existing workspace folder. Defaults to the current workspace.
- `TASK` (required): the task ID, its first characters (at least 4), or its exact name in any case. No match, or several, exits 2.
- `--limit LIMIT`: how many runs to show, latest first. Default `10`.
- `--json`: print one line of JSON with `schedule_id`, `directory`, `name`, `prompt`, `model_profile_id`, `cron`, `enabled`, `catch_up`, `max_minutes`, `next_run_at`, `created_at`, `updated_at` and `runs`. Each run has `status`, `reason`, `session_id`, `summary`, `error` and its times in UTC.

## Examples
```bash
pbi-agent schedules show "Dependency check"
pbi-agent schedules show 53608ec8 --limit 50 --json
```

## Workflows
1. Read what a run did: copy its session ID, then `pbi-agent sessions show ID`.

## Related commands
- `pbi-agent sessions show`: read the conversation of a run.
- `pbi-agent schedules list`: find the task.

## Pitfalls
- A run has no session when it was skipped, when it could not start, or when its session was deleted.
- The history is kept as long as sessions are (`pbi-agent config maintenance show`).
