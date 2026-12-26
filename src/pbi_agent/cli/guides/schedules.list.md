# pbi-agent schedules list

List the scheduled tasks of the current workspace.

## Purpose
Shows the start of each ID, the name, the time, the next run and the last one.

## Usage
```text
pbi-agent schedules list [--workspace PATH] [--json]
```

## Options and arguments
- `--workspace PATH`: absolute path to an existing workspace folder. Defaults to the current workspace.
- `--json`: print one line of JSON, an array of tasks with `schedule_id`, `directory`, `name`, `prompt`, `model_profile_id`, `cron`, `enabled`, `catch_up`, `max_minutes`, `next_run_at`, `created_at`, `updated_at`, `active_run` and `last_run`. Times are in UTC.

## Examples
```bash
pbi-agent schedules list
pbi-agent schedules list --json
```

## Workflows
1. Find failures: `pbi-agent schedules list --json`, then look for `last_run.status` equal to `failed`.

## Related commands
- `pbi-agent schedules show`: the history of one task.

## Pitfalls
- Only tasks of the selected workspace are listed.
