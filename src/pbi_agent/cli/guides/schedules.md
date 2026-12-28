# pbi-agent schedules

Plan prompts that run by themselves at set times in the current workspace, and look at what they did.

## Purpose
A scheduled task is a prompt with a time and a model profile. Each run starts a session of its own that you can open and continue. Tasks belong to the workspace they were created in and always run in its folder. The web UI shows the same tasks under **Scheduled**. A pbi-agent chat worktree resolves to its project even when named explicitly. Passing the current sandbox folder also keeps its host workspace identity.

Approve browser access separately at setup only with explicit user consent. It defaults to off, including on existing tasks. See the `create` and `update` guides.

## Usage
```text
pbi-agent schedules [--workspace PATH] <action> ...
```

## Subcommands
- `pbi-agent schedules list`: list the tasks with their next and last run. Guide: `pbi-agent schedules list --doc`.
- `pbi-agent schedules show`: show one task and its history. Guide: `pbi-agent schedules show --doc`.
- `pbi-agent schedules create`: create a task. Guide: `pbi-agent schedules create --doc`.
- `pbi-agent schedules update`: change a task, or switch it on or off. Guide: `pbi-agent schedules update --doc`.
- `pbi-agent schedules delete`: delete a task and its history. Guide: `pbi-agent schedules delete --doc`.
- `pbi-agent schedules run`: run a task now, without the web app. Guide: `pbi-agent schedules run --doc`.

An action is required: `pbi-agent schedules` alone is a usage error and exits 2.

## Options and arguments
Every action accepts `--workspace PATH` before or after the action name. Use an absolute folder path, or omit it for the current workspace.

## Examples
```bash
pbi-agent schedules create --name "Dependency check" --prompt "List outdated dependencies and their risks." --cron "0 9 * * mon-fri"
pbi-agent schedules list --workspace /projects/example
pbi-agent schedules show "Dependency check"
```

## Workflows
1. For an agent that is asked to plan something: agree on the prompt, the time and the model profile with the user, run `pbi-agent schedules create`, then tell the user when it runs next.
2. Try a new task at once with `pbi-agent schedules run`, or with **Run now** in the web UI.
3. Read a result: take the session ID from `pbi-agent schedules show TASK`, then `pbi-agent sessions show ID`.

## Related commands
- `pbi-agent web`: runs the tasks and shows their history.
- `pbi-agent run`: run a prompt once.
- `pbi-agent config model-profiles list`: list the model profiles.

## Pitfalls
- Tasks run while `pbi-agent web` is open. For anything that must run in any case, call `pbi-agent schedules run` from the scheduler of the operating system.
- The app looks for due tasks every 5 minutes, at 9:00, 9:05 and so on. A task at 9:03 starts at 9:05.
- Nobody approves what a run does. The tools allowed in the model profile are the real limit.
- A scheduled run cannot create, change, delete or start scheduled tasks.
