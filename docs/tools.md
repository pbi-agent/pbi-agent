---
title: 'Built-in Tools'
description: 'The provider-agnostic function tools available to the pbi-agent runtime.'
---

# Built-in Tools

The core tools are `shell` for workspace operations, `read_media` for image input, and `sub_agent` for delegation. Web tools, interactive clarification, and extensions can add capabilities.

Project-local MCP servers are discovered from `.agents/mcp.json` and their tools are merged into the same runtime catalog at startup. Those tools are exposed to the model as ordinary function tools with per-server namespacing, so a tool named `say_hi` from the `echo` server is sent to the model as `echo__say_hi`.

## Availability controls

The default configurable tools are `shell`, `read_media`, and `sub_agent`.
Select tools by name in **Tool visibility**, `--allowed-tools`, or `allowed_tools`.
An explicit list replaces the defaults. An empty list disables all configurable tools. `web_search`, `read_web_url`, `browser_use` and `computer` are independent opt-ins. MCP tools are configured separately.

**Todo tracking** is on by default for main sessions. The agent uses `replace` to set an ordered list of up to 100 strings (1–300 characters each). The first step starts automatically. After verifying each step, the agent calls `next` once to complete it and start the first pending step in the same update. If no pending steps remain, the last active step is marked done and no new step starts.

The agent can use `read` to check the list or `update` to change a step’s status by its 1-based position. Only one step can be in progress. If the agent blocks the active step, it uses `update` to set another step to `progress` before calling `next` again. The live list survives a browser refresh. Resuming a saved session starts with an empty list. Like other tools, Todo passes arguments and results to hooks and records them in tool history and traces. Use **Settings → Preferences → Track multi-step work** to set the default for new sessions. Existing sessions and their forks keep the original setting.

```bash
pbi-agent run --allowed-tools shell,read_media,sub_agent -p "Explain this repository."
pbi-agent run --allowed-tools web_search,read_web_url -p "Research the latest Python release."
```

Old groups (`read`, `write`, `web`, `sub-agent`, `ask-user`) are not aliases. Update saved lists in `~/.pbi-agent/config.json` and project frontmatter before running. Invalid saved tool names block config loading instead of falling back to shell access. `read_media` only reads images; there is no read-only text tool.

Precedence is replacement-based: command frontmatter, sub-agent frontmatter, or
`pbi-agent run` CLI flags replace the selected profile's tool allow-list for
that turn/run. When absent, the selected profile settings apply.

Command and sub-agent frontmatter can also scope composition lists. A command
with `sub_agents: confidence-checker` exposes only that project agent through
the `sub_agent` tool for the command turn and requires `agent`; the
built-in `default` child agent is not exposed in that scoped mode. A sub-agent
with `sub_agents: fixer` can delegate only to that nested project agent, subject
to the same tool visibility rules and the nested depth cap.

| Tool | Destructive | Purpose |
| --- | --- | --- |
| `shell` | yes | Run a shell command in the workspace and return stdout, stderr, and exit code. |
| `read_media` | no | Attach a local image to the model context. |
| `interact` | no | Ask for input or show a report in web chat, with [Interactive mode](#interactive-mode) on. |
| `sub_agent` | no | Delegate a self-contained task to an isolated child agent. |
| `read_web_url` | no | Fetch a public web page through Firecrawl scrape, falling back to markdown.new, and return Markdown. |
| `web_search` | no | Search the public web through Firecrawl and return source results. |
| `browser_use` | yes | Control your running Chrome, including signed-in sites, and record the work. |
| `computer` | yes | See and control desktop apps on macOS and Windows. |

## Interactive mode

`interact` lets the agent ask with a form or show a report in web chat. It is available whenever [Interactive mode](/interactive-mode) is on, even with an empty tool list, so don't list it in profiles, flags or frontmatter. One-shot runs and child agents cannot use it.

- [Interactive Mode](/interactive-mode) shows every kind of question, with a picture and its JSON.
- [Visuals](/visuals) shows every chart, table and diagram for answers and reports.

The agent can request examples with `help` alone: `input`, `display`, `layout`, `changes` or `preview`. A form waits for the answer. A report returns `{"status":"displayed"}` right away.

## MCP Tools

Discovered MCP tools behave like built-in function tools from the model's point of view:

- They are loaded from `.agents/mcp.json` at startup.
- Each server contributes tools after a simple namespaced rename of the form `server__tool`.
- The UI shows a friendly `mcp:server/tool` label when rendering tool activity.
- The runtime skips broken server entries and continues loading the rest.

MCP tools follow the JSON schema advertised by the server during `list_tools()`. They are passed through to the underlying MCP server with the original tool name and arguments.

## `shell`

Each command starts in a fresh local shell at the workspace root. Use `cd` within the command for another directory. Use local commands for reading, searching, editing, builds and tests.

| Parameter | Type | Required | Notes |
| --- | --- | --- | --- |
| `intent` | `string` | yes | Short 3-8 word summary shown in the UI. |
| `command` | `string` | yes | Shell command to run. |
| `async_after_ms` | `integer` | no | Foreground wait in milliseconds (0–300000, default 30000). Zero starts in the background immediately. |

```json
{
  "intent": "Run CLI tests",
  "command": "uv run pytest tests/cli",
  "async_after_ms": 60000
}
```

Normal commands get no stdin. When the wait expires, the same process continues as a managed task with automatic completion delivery. If handoff is unavailable, the process is stopped. The background lifetime limit is 30 minutes.

The model sees plain text, not JSON: a status line (`exit 0`, `exit 1 · 2.4s`, `timeout 30.0s`, `interrupted`, or `background bg-…`), then stdout, then a `[stderr]` block only when stderr is non-empty, then one `[...]` notice line when output was truncated or partly shown already. The structured result is kept for the UI, traces and hooks.

Output is not summarized. Stdout and stderr share 12,000 characters per result, excluding status and metadata. Each gets half when both are large; a shorter stream leaves the rest to the other. For truncated output, read the reported recovery file under `~/.pbi-agent/shell-output/` after completion. Daily startup maintenance deletes logs older than 24 hours.

Live buffers retain the first and last 128,000 characters per stream. The runtime can save up to 32 MiB of displaced content per stream for recovery. If that limit is exceeded or storage fails, complete recovery is not guaranteed.

## Background tasks

`pbi-task` is built into the `shell` tool. Nothing is installed on `PATH`. When `shell` is enabled, the model's instructions tell it to send `pbi-task` alone for usage. The harness handles the command before launching a local shell and uses the current session's task manager. Send each command as a separate `shell` call, not inside a pipeline, script, or terminal.

```text
pbi-task list
pbi-task status ID
pbi-task output ID [--from-start]
pbi-task stop ID
pbi-task start -- python3 -i
pbi-task send ID 'print(42)\n'
```

`start` creates an interactive POSIX terminal. `send`, `output` and automatic completion return new output by default.

Background tasks work in web chat sessions, `pbi-agent run`, board and channel tasks, and sub-agents. In web chat, a finished task's result is delivered as a follow-up (or wakes an idle session). In the other runs, results are injected at the next tool step; if the model ends its turn while tasks are still running, the run waits for the next result and wakes the model with it, up to 5 times. Sub-agents keep their own tasks, bounded by their time budget. Running tasks are killed when the run or sub-agent ends.

::: danger
`shell` runs with the host user's permissions, including file writes. Tool visibility is not a sandbox.

:::

## `sub_agent`

Delegate a focused task to a child agent. The built-in `default` child uses the
parent provider/runtime with the configured sub-agent model. A project sub-agent
can set `model_profile_id` and `allowed_tools` in `.agents/agents/*.md` to
override the child runtime and built-in tool visibility for that delegated run.

| Parameter | Type | Required | Notes |
| --- | --- | --- | --- |
| `task` | `string` | yes | Initial task or follow-up message. |
| `task_id` | `string` | no | Steer a running background child using its `bg-…` ID. |
| `session_id` | `string` | no | Continue a completed child conversation. |
| `agent` | `string` | scoped catalogs only | Project agent name. Omit for the generalist when unscoped. |
| `background` | `boolean` | no | Return a task ID and deliver the result later. |

```json
{
  "task": "Review the recent CLI parser changes and summarize any risks.",
  "agent": "code-reviewer"
}
```

To steer a child started with `background: true`, the main session calls `sub_agent` again with the returned task ID:

```json
{"task_id": "bg-12345678", "task": "Focus on backward compatibility."}
```

This queues the message in the same child, without starting another run. The child reads it at the next tool checkpoint or, if none remains, at the end of the turn. Once the child has completed, use `session_id` instead. In web chat, these messages share the user's follow-up queue for that child. Omit `background` and `session_id` when steering.

Runtime behavior:

- Saved results end with `[sub-agent session: <id>]`, including background results. Pass that ID as `session_id` with the next `task`. Omit both IDs to start a new isolated conversation.
- A follow-up defaults to the original agent. Scoped catalogs still require an allowed `agent`. An unknown ID, wrong owner or different agent returns `unknown_sub_agent_session`; concurrent calls return `sub_agent_session_busy`.
- An interrupted follow-up leaves the last completed call intact. After a failure or timeout, start a new child (`sub_agent_session_not_completed`).
- The default child uses `PBI_AGENT_SUB_AGENT_MODEL` or `--sub-agent-model` by default.
- A project sub-agent with `model_profile_id` uses that saved profile for the child run. Without it, the child inherits the parent runtime and switches to the configured sub-agent model.
- A project sub-agent with `allowed_tools` replaces the inherited/profile built-in tool allow-list for the child run. Without it, the effective parent/profile tool visibility applies.
- Nested delegation requires an explicit scoped list and the `sub_agent` tool.
- Unknown `agent` values are rejected before the child session starts.
- Each call, including any compaction, is bounded to `400` provider requests or `1800` elapsed seconds, whichever happens first.

See [Project Sub-agents](/customization/sub-agents#sub-agent-tool-visibility)
for sub-agent `allowed_tools` frontmatter.

## `read_media`

Pass `{"path":"artifacts/screenshot.png"}` to attach an image, not base64 text. PNG, JPEG, WebP, HEIC and HEIF are supported up to 20 MiB, subject to provider support.

## `read_web_url`

Fetch a public web page through Firecrawl scrape and return bounded Markdown
content. If Firecrawl fails, is rate limited, or returns no usable Markdown,
the tool falls back to `markdown.new`.

| Parameter | Type | Required | Notes |
| --- | --- | --- | --- |
| `url` | `string` | yes | Absolute `http` or `https` URL to convert. |

```json
{
  "url": "https://example.com"
}
```

## `web_search`

Search the public web through Firecrawl and return bounded source results.

| Parameter | Type | Required | Notes |
| --- | --- | --- | --- |
| `query` | `string` | yes | Search query. |
| `limit` | `integer` | no | Result limit. Defaults to `5`; values above `10` are capped. |

```json
{
  "query": "btc live price",
  "limit": 5
}
```

## `browser_use`

Work in your running Chrome: tabs, navigation, clicks, typing, screenshots, the accessibility tree, JavaScript, raw DevTools commands and recordings. It needs a one-time setting in Chrome. See [Browser Control](/browser-use) for setup, actions, recordings and safety.

| Parameter | Type | Required | Notes |
| --- | --- | --- | --- |
| `action` | `string` | yes | What to do, such as `open`, `snapshot`, `click` or `type`. |
| `ref` | `integer` | no | Element number from the last `snapshot`. `selector`, or `x` and `y`, also work. |

```json
{
  "action": "type",
  "ref": 3,
  "text": "a@b.co"
}
```

## `computer`

See and control desktop apps on macOS and Windows. After session approval it acts without asking again, so read [Computer Use](/computer-use) before you turn it on.

| Parameter | Type | Required | Notes |
| --- | --- | --- | --- |
| `intent` | `string` | yes | Short 3-8 word summary shown in the UI. |
| `actions` | `array` | yes | 1 to 50 actions. They run in order and stop at the first failure. |
| `app` | `string` | no | App to control in the background. Omit it for the full screen. |
| `window` | `string` | no | Part of a window title, if the app has several. |
| `display` | `integer` | no | Full screen only. `1` is the main display. |

```json
{
  "intent": "Add milk to the list",
  "app": "Notes",
  "actions": [
    {"type": "click", "name": "New Item"},
    {"type": "set", "name": "Title", "text": "Milk"},
    {"type": "wait", "text": "Saved"}
  ]
}
```

| Action | Fields |
| --- | --- |
| `screenshot`, `list_apps` | none |
| `zoom` | `x`, `y`, `width`, `height` |
| `find` | `text`; without it, all controls |
| `click`, `double_click`, `triple_click`, `right_click` | `x` and `y`, `ref` from `find`, or `name`; optional `modifiers` |
| `move` | `x`, `y` |
| `drag` | `x`, `y`, `to_x`, `to_y` |
| `scroll` | `direction`, `amount` in pixels; optional `x` and `y`, `ref` or `name` |
| `type` | `text` to insert; optional `ref` or `name` |
| `set` | `ref` or `name`, and `text`: the new content of a field, a drop-down option, or a number for a slider |
| `key` | `keys`, such as `cmd+s`; optional `repeat` |
| `wait` | `seconds`, up to 30; or `text` to wait for, with `gone` until it disappears |
| `open_app` | app name in `text`; full screen only |

A `name` is the full name of an element, ignoring upper and lower case. It is looked up when the action runs, for up to three seconds, so one call can open a dialog and fill it in. If several elements have the name, or none, the batch stops and lists candidates with a `ref`. `set` checks what the element shows afterwards and stops the batch if that is something else.

Every call returns a new screenshot, also after a failure. Coordinates are pixels in the latest screenshot of the same app or display, whatever the display scaling. If a window or display has moved or changed size since, the action is refused and the new screenshot shows the current state. Text read from the screen reaches the model in a separate block marked as data.

## Parallel Tool Execution

`pbi-agent` executes tool calls through a `ThreadPoolExecutor` when more than one tool call is returned and `--max-tool-workers` is greater than `1`.

| Setting | Effect |
| --- | --- |
| `--max-tool-workers 1` | Force serial tool execution |
| `--max-tool-workers 4` | Default parallel worker count |
| multiple tool calls + workers > 1 | Execute concurrently and return results in call order |
| several `browser_use` calls | Always run in the order given; after a failure the rest are skipped |
| any `computer` call among them | Run all of them one after the other |

::: tip
Parallelism is runtime-wide, not provider-specific. The provider decides how to represent tool calls, but actual execution happens in the shared tool runtime.
:::
