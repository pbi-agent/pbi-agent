# pbi-agent config computer set

Change what the `computer` tool may do on this desktop.

## Purpose
Writes the `computer` settings to `~/.pbi-agent/config.json` (or the file named by
`PBI_AGENT_INTERNAL_CONFIG_PATH`). Running sessions use them from their next
desktop action. Settings you do not pass keep their value.

This does not turn the tool on. Model profiles do that, with
`pbi-agent config model-profiles update ID --allowed-tools ...`.

## Usage
```text
pbi-agent config computer set [--full-screen {on,off}] [--blocked-apps APPS]
```

## Options and arguments
- `--full-screen {on,off}`: `on` (default) also allows the real mouse and
  keyboard on the whole screen, and lets a background app come to the front for a
  moment when a command needs that. `off` leaves only background control.
- `--blocked-apps APPS`: comma-separated apps the agent may never see or control.
  Replaces the whole list; an empty string clears it. Names match an app's name,
  bundle ID or process name, and also `NAME 7` style versions. Two entries are
  windows: `pbi-agent` is pbi-agent's own web page, and `Privacy & Security settings`
  is that section of macOS System Settings. The second also covers Bluetooth and
  Focus, which share their names with pages in that section.

At least one option is required.

## Examples
```bash
# Only background control
pbi-agent config computer set --full-screen off
# Replace the blocked list
pbi-agent config computer set --blocked-apps "pbi-agent,Privacy & Security settings,1Password,Messages"
```

It prints the saved values and exits 0.

## Workflows
1. Add one app: copy the list from `pbi-agent config computer show`, append the
   app, and pass the full list to `pbi-agent config computer set --blocked-apps`.

## Related commands
- `pbi-agent config computer show`: read the current values.
- `pbi-agent web`: Settings > Computer use edits the same values.

## Pitfalls
- Without options it fails with `Error: Pass --full-screen or --blocked-apps.`
  and exits 2.
- Clearing the list also unblocks pbi-agent's own window and password managers.
- A blocked app stays reachable through `shell` commands you allow.
