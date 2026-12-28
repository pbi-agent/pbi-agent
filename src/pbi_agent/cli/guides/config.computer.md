# pbi-agent config computer

Show or change what the `computer` tool may do on this desktop.

## Purpose
The `computer` tool lets the agent see and control desktop apps on macOS and
Windows without asking first. It is off until a model profile lists it in its
tools (`pbi-agent config model-profiles update ID --allowed-tools ...` or the web
Settings page). This command manages the limits that apply once it is on:

- `full_screen`: whether the agent may use the real mouse and keyboard on the
  whole screen, or only control one app in the background;
- `blocked_apps`: apps the agent may never see or control.

Both are stored under `computer` in `~/.pbi-agent/config.json`. Nothing in a
project's `.agents` folder can change them, and a project command cannot turn the
tool on.

## Usage
```text
pbi-agent config computer <action> [OPTIONS ...]
```

## Subcommands
- `pbi-agent config computer show`: print the limits and whether the desktop is ready. Guide: `pbi-agent config computer show --doc`.
- `pbi-agent config computer set`: change the limits. Guide: `pbi-agent config computer set --doc`.

An action is required: `pbi-agent config computer` alone prints a usage error
(`the following arguments are required: <action>`) and exits 2.

## Options and arguments
No options besides `-h/--help` and `--doc`.

## Examples
```bash
# See the limits and any missing macOS permission
pbi-agent config computer show
# Only allow background control of one app at a time
pbi-agent config computer set --full-screen off
```

## Workflows
1. Turn it on: `pbi-agent config model-profiles update analysis --allowed-tools shell,read_media,computer`,
   then `pbi-agent config computer show` and grant what it lists.
2. Run it: `pbi-agent --profile-id analysis run -p "..."`. Stop it with
   Ctrl-C, or with Esc while it controls the full screen.

## Related commands
- `pbi-agent config model-profiles`: turns the tool on or off per model profile.
- `pbi-agent run`: can use the tool, because someone can watch and stop it.
- `pbi-agent web`: Settings > Computer use edits the same limits.

## Pitfalls
- Sub-agents, Kanban tasks, channels and `pbi-agent sandbox` never get the tool.
- Only one session can control the desktop at a time.
- Windows does not let the tool control apps that run as administrator.
- Text on screen can mislead a model. Block apps the agent must not touch.
