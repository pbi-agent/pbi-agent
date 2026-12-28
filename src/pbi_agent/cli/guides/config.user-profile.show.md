# pbi-agent config user-profile show

## Purpose
Print all five fields, including global instructions. This is the same profile as Settings > Profile in the web UI.
Personal memory and model profiles are separate and unchanged.

## Usage
```text
pbi-agent config user-profile show [--json]
```

## Options and arguments
- `--json`: print an object with `preferred_name`, `role`, `about`, `preferences` and `instructions`.

Text output pairs each label with its `set` flag. Empty fields show `(not set)`; JSON uses an empty string. Multiline values appear indented below their labels. The last line points to editing help.

## Examples
```bash
pbi-agent config user-profile show
pbi-agent config user-profile show --json
```

## Workflows
Review the current profile with `pbi-agent config user-profile show` before editing it.
Run the same command after editing to verify the saved fields.

## Related commands
- `pbi-agent config user-profile --doc`: all user profile actions.
- `pbi-agent config model-profiles`: manage model profiles instead.

## Pitfalls
Output may contain private information. Avoid sharing terminal logs.
