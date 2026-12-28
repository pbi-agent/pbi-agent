# pbi-agent config user-profile set

## Purpose
Replace only the fields you supply across all workspaces. Values are not appended. This is the same profile as Settings > Profile in the web UI.
Personal memory and model profiles are separate and unchanged.

**Preferences or instructions?**
- `--preferences` describes how to reply: tone, length and format. Example: "Summarize changes in bullets."
- `--instructions` describes how to act across workspaces. Example: "Ask before committing."

The agent receives both fields together. Neither automatically overrides the other, so avoid conflicting directions.

## Usage
```text
pbi-agent config user-profile set [--name NAME] [--role ROLE] [--about ABOUT | --about-file PATH] [--preferences PREFERENCES | --preferences-file PATH] [--instructions INSTRUCTIONS | --instructions-file PATH]
```

## Options and arguments
Supply at least one field. Values are trimmed. Use an empty string to clear a field.
If a value starts with `-`, join it with `=`, as in `--preferences="--brief"`.
- `--name NAME` or `--preferred-name NAME`: preferred name (200 characters).
- `--role ROLE`: role (500 characters).
- `--about ABOUT`: background (4,000 characters).
- `--preferences PREFERENCES`: response preferences (8,000 characters).
- `--instructions INSTRUCTIONS`: global instructions (12,000 characters).
- `--about-file PATH`: read background from a file.
- `--preferences-file PATH`: read response preferences from a file.
- `--instructions-file PATH`: read global instructions from a file.

File options read UTF-8 text, or stdin with `-`. The same limits apply. Use either the text or the file option for a field, and stdin for only one field.
Use each option once. Name and role must be a single line.

## Examples
```bash
pbi-agent config user-profile set --name Alex --role Engineer --about "I build developer tools."
pbi-agent config user-profile set --instructions-file rules.txt
pbi-agent config user-profile set --instructions-file - < rules.txt
pbi-agent config user-profile set --about-file about.txt --preferences-file preferences.txt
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
Empty or whitespace-only input clears the field, including when reading from a file or stdin.
Shell history may retain values. Do not include secrets.
