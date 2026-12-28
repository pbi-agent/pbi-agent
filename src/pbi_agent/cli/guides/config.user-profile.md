# pbi-agent config user-profile

## Purpose
Manage the user profile shared across workspaces. This is the same profile as Settings > Profile in the web UI.
Personal memory and model profiles are separate and unchanged.

**Preferences or instructions?**
- `--preferences` describes how to reply: tone, length and format. Example: "Summarize changes in bullets."
- `--instructions` describes how to act across workspaces. Example: "Ask before committing."

The agent receives both fields together. Neither automatically overrides the other, so avoid conflicting directions.

## Usage
```text
pbi-agent config user-profile <action> [OPTIONS ...]
```

## Subcommands
- `pbi-agent config user-profile show`: Print all five fields, including global instructions, as text or JSON. Guide: `pbi-agent config user-profile show --doc`.
- `pbi-agent config user-profile set`: Replace only the fields you supply across all workspaces. Values are not appended. Guide: `pbi-agent config user-profile set --doc`.
- `pbi-agent config user-profile reset`: Clear all five fields, including global instructions, after confirmation. Guide: `pbi-agent config user-profile reset --doc`.

## Options and arguments
Without an action, the command prints help. Choose one action: `show`, `set` or `reset`.

## Examples
```bash
pbi-agent config user-profile show
pbi-agent config user-profile set --name Alex --role Engineer --about "I build developer tools."
pbi-agent config user-profile set --instructions-file rules.txt
pbi-agent config user-profile show --json
pbi-agent config user-profile set --preferred-name "Alex Lee"
pbi-agent config user-profile set --preferences "Keep responses concise" --instructions "Ask before committing"
```

## Workflows
Review the current profile with `pbi-agent config user-profile show` before editing it.
After a change, run `pbi-agent config user-profile show` to verify the saved fields.

## Related commands
- `pbi-agent config user-profile --doc`: all user profile actions.
- `pbi-agent config model-profiles`: manage model profiles instead.

## Pitfalls
Changes apply across workspaces, not just the current directory.
