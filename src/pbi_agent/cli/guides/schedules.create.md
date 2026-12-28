# pbi-agent schedules create

Create a task that runs a prompt at set times in the current workspace.

## Purpose
Saves the task and plans its first run. It does not run the task now. Agents: a task keeps running and costing money without anyone watching, so confirm the prompt, the time and the model profile with the user before you create it.

## Usage
```text
pbi-agent schedules create [--workspace PATH] --name NAME --prompt PROMPT --cron CRON [--profile-id PROFILE_ID] [--allow-browser-use | --no-allow-browser-use] [--catch-up | --no-catch-up] [--max-minutes MAX_MINUTES] [--disabled] [--json]
```

## Options and arguments
- `--allow-browser-use` / `--no-allow-browser-use`: Pre-approve Chrome control for every run of this task. Off by default, including for existing tasks. Edit the task to change it. Only grant access with explicit user consent. This does not enable hidden tools.
- `--workspace PATH`: absolute path to an existing workspace folder. Defaults to the current workspace.
- `--name NAME` (required): short name, shown in the web UI and in the title of each run's session. At most 120 characters.
- `--prompt PROMPT` (required): what the agent does on each run. Every run starts a new session and knows nothing about earlier ones, so say everything it needs. Slash commands of the project work.
- `--cron CRON` (required): five fields (minute, hour, day of the month, month, day of the week) in the local time of this computer. Lists, ranges, steps and English short names work (`0 9 * * mon-fri`), and so do `@hourly`, `@daily`, `@weekly`, `@monthly` and `@yearly`. With both day fields set, either one is enough. Times less than 5 minutes apart are refused.
- `--profile-id PROFILE_ID`: saved model profile. An unknown one exits 2. An empty value, `--profile-id ""`, uses the profile that is active at each run, which is the default.
- `--catch-up, --no-catch-up`: whether a time that was missed, because the app was closed or the computer asleep, runs once as soon as possible (default: on). Several missed times still give one run.
- `--max-minutes MAX_MINUTES`: stop a run after this long, from 1 to 1440 minutes. Default `60`.
- `--disabled`: save the task switched off.
- `--json`: print the task as one line of JSON with `schedule_id`, `directory`, `name`, `prompt`, `model_profile_id`, `cron`, `enabled`, `catch_up`, `max_minutes`, `next_run_at`, `created_at`, `updated_at`. Times are in UTC.

## Examples
```bash
# 9:00 from Monday to Friday with a saved profile
pbi-agent schedules create --name "Dependency check" --prompt "List outdated dependencies and their risks." --cron "0 9 * * mon-fri" --profile-id fast

# Every two hours, without making up for missed times
pbi-agent schedules create --name "Watch CI" --prompt "Check the CI of the main branch and explain failures." --cron "0 */2 * * *" --no-catch-up
```

## Workflows
1. List the profiles with `pbi-agent config model-profiles list`, create the task, then check the next run in the output.
2. Try it with `pbi-agent schedules run`.

## Related commands
- `pbi-agent schedules update`: change the task later.
- `pbi-agent schedules run`: try it now.
- `pbi-agent web`: must be open for the task to run by itself.

## Pitfalls
- A note on stderr tells when no web app is running. The task is saved, but nothing runs it.
- If the task belongs to a sandbox, the CLI warns when that workspace needs to be opened in the sandbox web app.
- Quote the cron expression, or the shell replaces `*` with file names.
- A slash command that names its own model profile uses that one instead.
- Mistakes such as an empty name or an unknown profile exit 2 and save nothing.
