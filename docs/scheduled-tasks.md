---
title: 'Scheduled Tasks'
description: 'Run prompts by themselves at set times, and follow what each run did.'
---

# Scheduled Tasks

A scheduled task is a prompt with a time and a model profile, such as a dependency check every weekday at 9:00. Each run starts a session of its own that you can open and continue.

Open **Scheduled** in the sidebar. The list shows tasks across all workspaces, and next to it the settings and history of the selected one.

Choose a workspace when creating a task. The default is the current workspace. In the CLI, use `pbi-agent schedules create --workspace /absolute/path` with the usual task options. All schedule commands accept this option.

A task created from a pbi-agent chat worktree belongs to the project folder, even when you pass the worktree path explicitly. In a sandbox, the mounted workspace keeps its host identity.

::: warning Runs need the app
Tasks run while `pbi-agent web` is running and their folder is available. If the folder is registered as a sandbox, open that workspace in the sandbox web app. Switching to another workspace does not stop them. For work that must happen in any case, see [Without the web app](#without-the-web-app).
:::

The app releases a workspace it opened only for scheduled runs once its queue is empty and all runs have ended. If you open the workspace yourself, the app keeps it open.

## Create a task

There are three ways, and all of them create the same kind of task.

- **Web UI:** **Scheduled → New task**.
- **Chat:** ask for it, for example "Every weekday at 8:30, list the open TODO notes". The agent confirms the details with you and then creates the task.
- **Terminal:**

```bash
pbi-agent schedules create \
  --name "Dependency check" \
  --prompt "List outdated dependencies and their risks." \
  --cron "0 9 * * mon-fri" \
  --profile-id fast
```

| Setting | Meaning |
| --- | --- |
| Prompt | What the agent does on each run. A run does not know the ones before it, and nobody can answer questions. Project slash commands work. |
| When | Every hour, every day, Monday to Friday, every week, or a cron expression. |
| Model profile | A saved profile, or the one that is active at each run. A slash command that names its own profile uses that one. |
| Run once later when a time was missed | On by default. However many times were missed, the task runs once. |
| Stop a run after | Time limit in minutes, 60 by default. |

Saving a task does not run it. Use **Run now** to try it.

## When tasks run

- Times are in the time zone of the computer that runs pbi-agent. The form shows it, together with the next three runs.
- The app checks every 5 minutes, at 9:00, 9:05 and so on. A task at 9:03 starts at 9:05. Times less than 5 minutes apart are refused.
- A time is skipped while the run before it still works. The history says so.
- At most two tasks of a workspace run at once. Others wait for a free place.
- A time that was missed by more than 10 minutes counts as missed, for example because the computer was asleep.

### Cron expressions

Five fields: minute, hour, day of the month, month, day of the week.

| Expression | Runs |
| --- | --- |
| `0 9 * * 1-5` | 9:00 from Monday to Friday |
| `*/30 8-18 * * *` | Every 30 minutes from 8:00 to 18:30 |
| `0 7 1 * *` | 7:00 on the first of each month |
| `@daily` | Midnight. `@hourly`, `@weekly`, `@monthly` and `@yearly` work as well |

With both day fields set, either one is enough, as in other cron programs. A time that does not exist when summer time starts runs an hour later, and a time that comes twice in autumn runs once.

## History

Every run is listed with its status, start, duration and result. **Open session** leads to the conversation, also while the run works. The clock next to the title of the session leads back to the task.

Sessions of scheduled tasks stay out of the session list, so that frequent tasks do not flood it. The search finds them, and once you continue one it is listed like any other. A mark on **Scheduled** in the sidebar tells that a task failed since you last looked.

The history is kept as long as sessions are (**Settings → Maintenance**).

## Safety

Nobody can answer questions during a run. Give scheduled tasks a [model profile](/model-profiles) with only the tools they need. The form shows which ones a profile allows.

- Browser access requires advance consent on the task, even for existing tasks. Enable Chrome control in the task form or use `--allow-browser-use` on `schedules create` or `schedules update` only after user confirmation. `--no-allow-browser-use` turns it off.
- Runs never get the `computer` tool or questions to the user.
- A scheduled run cannot create, change, delete or start scheduled tasks.
- Runs work in the workspace folder itself, where you may be working too.
- When the model profile of a task is deleted, its runs fail with that reason. They never switch to another model.

## Without the web app

`pbi-agent schedules run` runs a task once in the terminal and saves the run in its history. Let cron, launchd or Task Scheduler call it for tasks that must not depend on the web app. Save such a task with `--disabled`, so that it does not run twice:

```bash
pbi-agent schedules create --name "Nightly report" --prompt "Write the report." --cron "0 2 * * *" --disabled
pbi-agent schedules run "Nightly report"
```

See [`pbi-agent schedules`](/cli#pbi-agent-schedules) for all commands.
