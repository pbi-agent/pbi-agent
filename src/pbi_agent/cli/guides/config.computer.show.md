# pbi-agent config computer show

Print the desktop control limits and whether the desktop is ready.

## Purpose
Reads the `computer` settings from `~/.pbi-agent/config.json` (or the file named
by `PBI_AGENT_INTERNAL_CONFIG_PATH`) and checks the permissions that macOS needs.
It never changes anything and shows no system dialog.

## Usage
```text
pbi-agent config computer show
```

## Options and arguments
No options besides `-h/--help` and `--doc`.

## Examples
```bash
# Print the limits and the desktop state
pbi-agent config computer show
```

Output has one line per setting:

```text
full_screen: on
blocked_apps: pbi-agent, Privacy & Security settings, 1Password
desktop: Terminal still needs Accessibility
```

`desktop` is `ready` when the tool can work, names the app and its missing
permissions on macOS, or says that the system is not supported.

## Workflows
1. Fix a permission: open System Settings > Privacy & Security, turn on the app
   named in the `desktop` line, then run `pbi-agent config computer show` again.
2. Verify a change: `pbi-agent config computer set --full-screen off`, then
   `pbi-agent config computer show`.

## Related commands
- `pbi-agent config computer set`: change the limits.
- `pbi-agent config model-profiles list`: see which profiles have the tool.

## Pitfalls
- macOS grants permissions to the app pbi-agent was started from, such as
  Terminal. Started from another app, pbi-agent needs them again there.
- Exit code 0 even when a permission is missing.
