# pbi-agent schedules update

Change a scheduled task, or switch it on or off.

## Purpose
Changes only what you name. A new time, or switching the task on, plans the next run from now.

## Usage
```text
pbi-agent schedules update [--workspace PATH] [--name NAME] [--prompt PROMPT] [--cron CRON] [--profile-id PROFILE_ID] [--allow-browser-use | --no-allow-browser-use] [--catch-up | --no-catch-up] [--max-minutes MAX_MINUTES] [--enable | --disable] [--json] TASK
```

## Options and arguments
- `--allow-browser-use` / `--no-allow-browser-use`: Pre-approve Chrome control for every run of this task. Off by default, including for existing tasks. Edit the task to change it. Only grant access with explicit user consent. This does not enable hidden tools.
- `--workspace PATH`: absolute path to an existing workspace folder. Defaults to the current workspace.
- `TASK` (required): the task ID, its first characters (at least 4), or its exact name in any case. No match, or several, exits 2.
- `--name NAME`: short name, shown in the web UI and in the title of each run's session. At most 120 characters.
- `--prompt PROMPT`: what the agent does on each run. Every run starts a new session and knows nothing about earlier ones, so say everything it needs. Slash commands of the project work.
- `--cron CRON`: five fields (minute, hour, day of the month, month, day of the week) in the local time of this computer. Lists, ranges, steps and English short names work (`0 9 * * mon-fri`), and so do `@hourly`, `@daily`, `@weekly`, `@monthly` and `@yearly`. With both day fields set, either one is enough. Times less than 5 minutes apart are refused.
- `--profile-id PROFILE_ID`: saved model profile. An unknown one exits 2. An empty value, `--profile-id ""`, uses the profile that is active at each run.
- `--catch-up, --no-catch-up`: whether a time that was missed, because the app was closed or the computer asleep, runs once as soon as possible. Several missed times still give one run.
- `--max-minutes MAX_MINUTES`: stop a run after this long, from 1 to 1440 minutes.
- `--enable`: switch the task on.
- `--disable`: switch the task off. Its history stays and it can still be run by hand.
- `--json`: print the task as one line of JSON with `schedule_id`, `directory`, `name`, `prompt`, `model_profile_id`, `cron`, `enabled`, `catch_up`, `max_minutes`, `next_run_at`, `created_at`, `updated_at`.

## Examples
```bash
pbi-agent schedules update "Dependency check" --cron "30 7 * * 1"
pbi-agent schedules update "Dependency check" --disable
```

## Workflows
1. Pause a task with `--disable`, and go on later with `--enable`. Times in between are not made up for.

## Related commands
- `pbi-agent schedules show`: see the current values.

## Pitfalls
- Without any change it exits 2.
- A run that already works keeps the old values.
