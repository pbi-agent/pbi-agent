# pbi-agent sessions search

## Purpose
Find literal text in saved user inputs and assistant replies, ignoring case.
Each result shows the session ID, full title, role and matching message, newest first.

## Usage
```text
pbi-agent sessions search [--limit LIMIT] [--all-dirs] [--session-id ID] [--json] TEXT
```

## Options and arguments
- `TEXT`: nonblank substring. Quote phrases with spaces.
- `--limit LIMIT`: maximum matching messages (default 20, -1 for all).
- `--all-dirs`: search every workspace instead of the current one.
- `--session-id ID`: restrict to one exact ID regardless of workspace.
- `--json`: print an array with `session_id`, `title`, `role`, `content` and `created_at`.

## Examples
```bash
pbi-agent sessions search "authentication" --all-dirs
pbi-agent sessions search "release notes" --session-id 3f2c9a1b7d4e4f0a9b8c7d6e5f4a3b2c --json
```

## Workflows
Search across workspaces, then open a match with `pbi-agent sessions show ID`.

## Related commands
`pbi-agent sessions list` lists full titles without searching message text.

## Pitfalls
Titles, tool traces, local commands and compaction summaries are not searched.
Only retained messages are available. No matches returns success and an empty JSON array in JSON mode.
