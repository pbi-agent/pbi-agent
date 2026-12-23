# pbi-agent sessions show

## Purpose
Read saved user inputs and final assistant replies in order, without tool traffic.

## Usage
```text
pbi-agent sessions show [--include-tools] [--json] ID
```

## Options and arguments
- `ID`: exact saved session ID, from any workspace.
- `--include-tools`: interleave recorded tool calls and results by timestamp.
- `--json`: print a chronological array. Messages have `session_id`, `title`,
  `role`, `content` and `created_at`. Tool rows have role `tool`, `tool_name`,
  `tool_call_id`, `input`, `output`, `error_message`, `session_id` and `created_at`.

## Examples
```bash
pbi-agent sessions show 3f2c9a1b7d4e4f0a9b8c7d6e5f4a3b2c
pbi-agent sessions show 3f2c9a1b7d4e4f0a9b8c7d6e5f4a3b2c --include-tools --json
```

## Workflows
Find the ID with `pbi-agent sessions list`, then read the conversation before resuming.

## Related commands
`pbi-agent sessions search` finds messages by text.

## Pitfalls
Unknown IDs exit 1. Compaction may remove older turns. Local commands and
compaction summaries are omitted. Tool traces may expire or contain sensitive data.
