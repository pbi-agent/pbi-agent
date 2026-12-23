---
title: 'Workspace Reload'
description: 'Refresh workspace prompt files and project catalogs in a live session.'
---

# Workspace Reload

A session saves its system prompt on the first message and sends exactly that
text for the rest of its life, even if you continue it days later. Providers can
then reuse their prompt cache. Changes to workspace files, your profile, personal
memory or the date apply to new sessions only, until you reload.

Use the local session command:

```text
/reload
```

`/reload` does not call the model and is not stored as a user message. It
builds a new system prompt for the next message, so that message is not served
from the prompt cache. It re-reads:

- `INSTRUCTIONS.md`
- `AGENTS.md`
- project skill catalogs
- project sub-agent catalogs
- non-MCP tool definitions

In the web UI, `/reload` also refreshes the `@file` mention cache so newly
created, renamed, or removed workspace files show up in autocomplete. The web
app also refreshes that file-mention cache when a live session ends, which keeps
the next session's file suggestions current without silently changing an active
provider mid-task.

See [Session Commands](/session-commands) for the full `@file`, `!shell`, and
slash-command reference.

`/reload` does not reload MCP server configuration or MCP tool catalogs for the
active provider. Restart the session after changing `.agents/mcp.json` or an MCP
server's exposed tools.
