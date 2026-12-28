# pbi-agent config user-profile reset

## Purpose
Clear all five fields, including global instructions, after confirmation. This is the same profile as Settings > Profile in the web UI.
Personal memory and model profiles are separate and unchanged.

## Usage
```text
pbi-agent config user-profile reset [--yes]
```

## Options and arguments
- `--yes`: skip the confirmation prompt. Required when stdin is not an interactive terminal.

## Examples
```bash
pbi-agent config user-profile reset
pbi-agent config user-profile reset --yes
```

## Workflows
Review the current profile with `pbi-agent config user-profile show` before editing it.
After a change, run `pbi-agent config user-profile show` to verify the saved fields.

## Related commands
- `pbi-agent config user-profile --doc`: all user profile actions.
- `pbi-agent config model-profiles`: manage model profiles instead.

## Pitfalls
There is no undo. Any answer other than `y` or `yes` cancels. To clear just the role, use `pbi-agent config user-profile set --role ""`.
