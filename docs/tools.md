---
title: 'Built-in Tools'
description: 'The provider-agnostic function tools available to the pbi-agent runtime.'
---

# Built-in Tools

Most built-in tools are exposed through the shared tool registry across providers. Text files are searched, listed, and read through `explore_workspace`, which also attaches image files on providers that support multimodal image input. When the `read` group is disabled and `shell` is enabled, the model reads and searches files through `shell` instead.

Project-local MCP servers are discovered from `.agents/mcp.json` and their tools are merged into the same runtime catalog at startup. Those tools are exposed to the model as ordinary function tools with per-server namespacing, so a tool named `say_hi` from the `echo` server is sent to the model as `echo__say_hi`.

## Availability controls

All built-in tools are enabled by default. Saved model profiles, `pbi-agent run`,
project command frontmatter, and project sub-agent frontmatter can replace that
default with an allow-list.

In the browser app, edit a model profile in **Settings → Model Profiles** and
use **Tool visibility** to select these same groups for that profile.

The allow-list accepts these built-in tool groups:

| Tool group | Built-ins |
| --- | --- |
| `read` | `explore_workspace` |
| `write` | `apply_patch`, `replace_in_file`, `write_file` |
| `web` | `read_web_url`, `web_search` |
| `sub-agent` | `sub_agent` |
| `shell` | `shell` |

If `allowed_tools` is omitted, all built-ins remain available. If it is present,
only those groups are advertised and executable. MCP and extension tools are not
affected. Provider-specific edit-tool filtering still applies: V4A
providers use `apply_patch`, while other providers use `write_file` and
`replace_in_file`.

The `ask_user` clarification tool is UI-only. It is enabled by the browser
session's interactive mode by default. Project command frontmatter may also
declare the `ask-user` group in `allowed_tools` to make it available for that command
turn. It is not configurable through model profiles, sub-agent frontmatter, or
`pbi-agent run` tool allow-lists.

The `web` group controls both `read_web_url` and Firecrawl-backed `web_search`.
Omit `web` from `allowed_tools` to disable both.

Examples:

```bash
pbi-agent run --prompt "Inspect only" \
  --allowed-tools read

pbi-agent run --prompt "Fetch docs" \
  --allowed-tools read,web,shell

pbi-agent config profiles create --name ReadOnly --provider-id openai \
  --allowed-tools read,web
```

Project command or sub-agent frontmatter uses the same comma-separated key.
Project commands may additionally include `ask-user`:

```yaml
---
name: review
description: Review without writing files.
allowed_tools: read,shell
---
```

Precedence is replacement-based: command frontmatter, sub-agent frontmatter, or
`pbi-agent run` CLI flags replace the selected profile's tool allow-list for
that turn/run. When absent, the selected profile settings apply.

Command and sub-agent frontmatter can also scope composition lists. A command
with `sub_agents: confidence-checker` exposes only that project agent through
the `sub_agent` tool for the command turn and requires `agent_type`; the
built-in `default` child agent is not exposed in that scoped mode. A sub-agent
with `sub_agents: fixer` can delegate only to that nested project agent, subject
to the same tool visibility rules and the nested depth cap.

| Tool | Destructive | Purpose |
| --- | --- | --- |
| `shell` | yes | Run a shell command in the workspace and return stdout, stderr, and exit code. |
| `background_task` | yes | List, inspect, read new output of, send input to, or kill background tasks. |
| `apply_patch` | yes | Create, update, or delete files through a V4A diff-style file operation. |
| `sub_agent` | no | Delegate a scoped task to a child agent, optionally selecting a discovered project sub-agent type and inheriting parent context. |
| `explore_workspace` | no | Search workspace content/paths, read text files, list one directory level, and attach supported image files to the model context. |
| `read_web_url` | no | Fetch a public web page through Firecrawl scrape, falling back to markdown.new, and return Markdown. |
| `web_search` | no | Search the public web through Firecrawl and return source results. |

## MCP Tools

Discovered MCP tools behave like built-in function tools from the model's point of view:

- They are loaded from `.agents/mcp.json` at startup.
- Each server contributes tools after a simple namespaced rename of the form `server__tool`.
- The UI shows a friendly `mcp:server/tool` label when rendering tool activity.
- The runtime skips broken server entries and continues loading the rest.

MCP tools follow the JSON schema advertised by the server during `list_tools()`. They are passed through to the underlying MCP server with the original tool name and arguments.

## `shell`

Execute shell commands within the workspace root by default.

| Parameter | Type | Required | Notes |
| --- | --- | --- | --- |
| `intent` | `string` | yes | Short 3-8 word summary shown in the UI. |
| `command` | `string` | yes | Shell command to run. |
| `working_directory` | `string` | no | Relative directory inside the workspace. Absolute paths are only allowed if they stay within the workspace root. |
| `yield_time_ms` | `integer` | no | How long to wait for the command. Defaults to `30000`; values above `300000` are capped. A command still running then moves to the background instead of being killed. |
| `run_in_background` | `boolean` | no | Start the command in the background right away. |
| `background_timeout_ms` | `integer` | no | Lifetime cap for background commands. Defaults to `1800000` (30 minutes), maximum `7200000` (2 hours). |
| `tty` | `boolean` | no | Run under a pseudo-terminal (POSIX only) so the task can take input through `background_task` `input`. Stdout and stderr are merged. |
| `compression` | `boolean` | no | Compress output before returning it. Defaults to `true`. |

```json
{
  "intent": "Run CLI tests",
  "command": "uv run pytest -q tests/test_cli.py",
  "working_directory": ".",
  "yield_time_ms": 60000
}
```

`timeout_ms` was removed: passing it returns an error naming `yield_time_ms`. Foreground commands get no stdin, so a command that prompts fails fast instead of hanging. When a command outlives `yield_time_ms` and background tasks are available, it is handed over to a background task with its output so far; its result is delivered automatically when it finishes. Where background tasks are not available, the command is killed at `yield_time_ms`.

The model sees plain text, not JSON: a status line (`exit 0`, `exit 1 · 2.4s`, `timeout 30.0s`, `interrupted`, or `background bg-…`), then stdout, then a `[stderr]` block only when stderr is non-empty, then one `[...]` notice line when output was compressed, truncated, or partly shown already. The structured result is kept for the UI, traces and hooks.

Stdout and stderr are compressed by default (`compression: false` opts out) and each stream is bounded to 12,000 characters. Compression by `codetool-shell` can be lossy: besides whitespace cleanup it summarizes test-runner output, collapses repeated diagnostics, and omits opaque payloads. When either stream is truncated, or compression summarized or omitted content (ignoring whitespace and ANSI-only changes), the full raw stdout and stderr are written to a unique `shell-output-<id>.log` file under `~/.pbi-agent/shell-output/`. The model-facing notice then names that file, so the model can read it instead of re-running the command. No file is written when output is returned intact. Files are private to the user (mode `0600`). Files older than 24 hours are deleted by the daily startup maintenance, alongside session-data retention and upload cleanup; shell calls never scan the directory.

Background and handed-over tasks retain the first and last 128,000 characters per stream; `stdout_middle_dropped`/`stderr_middle_dropped` mark that the middle was lost. Their raw file is written once, after the task finishes, and reused for later reads; while a task is still running, reads return a notice instead of a file.

## `background_task`

Manage background tasks started by `shell` or `sub_agent`.

| Parameter | Type | Required | Notes |
| --- | --- | --- | --- |
| `action` | `string` | yes | `list`, `status`, `output`, `input`, or `kill`. |
| `task_id` | `string` | except `list` | Task id returned by `shell`/`sub_agent`. |
| `chars` | `string` | no | For `input`: text typed into a `tty` task (`\n` presses Enter, `\u0003` is Ctrl-C, `\u0004` is Ctrl-D). Empty waits for new output. |
| `wait_ms` | `integer` | no | For `input`: max wait for output (default `1000`, max `30000`); returns early once output settles or the task exits. |
| `from_start` | `boolean` | no | For `output`: re-read all retained output. |

`output`, `input` and the automatic finish message return only output the model has not seen yet, with a `[N earlier chars already shown]` note.

Background tasks work in web chat sessions, `pbi-agent run`, board and channel tasks, and sub-agents. In web chat, a finished task's result is delivered as a follow-up (or wakes an idle session). In the other runs, results are injected at the next tool step; if the model ends its turn while tasks are still running, the run waits for the next result and wakes the model with it, up to 5 times. Sub-agents keep their own tasks, bounded by their time budget. Running tasks are killed when the run or sub-agent ends.

::: danger
`shell` is marked destructive because it can run write-capable commands. The implementation confines `working_directory` to the workspace tree, but it does not try to sanitize the command itself.
:::

## `apply_patch`

Apply one file operation at a time with a V4A diff payload. For create/update
operations, a standard unified diff for the same single file is accepted as a
fallback and converted internally to V4A.

| Parameter | Type | Required | Notes |
| --- | --- | --- | --- |
| `operation_type` | `string` | yes | One of `create_file`, `update_file`, or `delete_file`. |
| `path` | `string` | yes | Relative path, or absolute path that still resolves within the workspace root. |
| `diff` | `string` | for create/update | Required for `create_file` and `update_file`; omitted for `delete_file`. |

Do not add a leading blank line to V4A diff bodies unless the target file really
contains that blank line in the matched context. If a V4A body accidentally
starts with a blank line, the tool retries once after stripping leading blank
lines and otherwise returns a targeted hint.

Create-file V4A body:

```text
+hello
+world
```

Update-file V4A body:

```text
 hello
-world
+there
```

Unified diff fallback for an update:

```diff
--- a/notes.txt
+++ b/notes.txt
@@ -1,2 +1,2 @@
 hello
-world
+there
```

::: warning
The `apply_patch` tool still performs one declared operation on one path per
call. It does not accept a full `*** Begin Patch` multi-file envelope. Inside
`pbi-agent`, it is a provider-agnostic function tool backed by
`pbi_agent.tools.apply_diff`.
:::

Tool output is capped to a bounded result that preserves both the beginning and end of long output while marking omitted content.

## `sub_agent`

Delegate a focused task to a child agent. The built-in `default` child uses the
parent provider/runtime with the configured sub-agent model. A project sub-agent
can set `model_profile_id` and `allowed_tools` in `.agents/agents/*.md` to
override the child runtime and built-in tool visibility for that delegated run.

| Parameter | Type | Required | Notes |
| --- | --- | --- | --- |
| `task_instruction` | `string` | yes | The delegated task and the context the child agent needs. |
| `include_context` | `boolean` | no | When `true`, the child inherits the parent conversation context when the provider supports it directly, or via transcript replay otherwise. Defaults to `false`. |
| `agent_type` | `string` | no | Optional project sub-agent name discovered from `.agents/agents/*.md`. Use `default` or omit the field for the built-in generalist child agent. |

```json
{
  "task_instruction": "Review the recent CLI parser changes and summarize any risks.",
  "include_context": true,
  "agent_type": "code-reviewer"
}
```

Runtime behavior:

- Child runs are isolated by default. Set `include_context` to `true` to inherit parent context.
- The default child uses `PBI_AGENT_SUB_AGENT_MODEL` or `--sub-agent-model` by default.
- A project sub-agent with `model_profile_id` uses that saved profile for the child run. Without it, the child inherits the parent runtime and switches to the configured sub-agent model.
- A project sub-agent with `allowed_tools` replaces the inherited/profile built-in tool allow-list for the child run. Without it, the effective parent/profile tool visibility applies.
- The child inherits the parent tool catalog, but `sub_agent` itself is disabled inside the child, so nested sub-agent calls fail fast even if `sub-agent` is included in `allowed_tools`.
- OpenAI and Google reuse the parent conversation checkpoint when available; other providers fall back to replaying the visible parent transcript plus the current live user turn.
- Unknown `agent_type` values are rejected before the child session starts.
- The child session is bounded to `400` provider requests or `1800` elapsed seconds, whichever happens first.

See [Project Sub-agents](/customization/sub-agents#sub-agent-tool-visibility)
for sub-agent `allowed_tools` frontmatter.

## `explore_workspace`

Search workspace contents/paths, read one text file, list one directory level, or view an image. The tool wraps `codetool-explore` and returns compact text directly to the model, without JSON wrapping on successful text results. Failures are reported as failed tool calls (`ok: false`).

| Parameter | Type | Required | Notes |
| --- | --- | --- | --- |
| `pattern` | `string` | yes | Search pattern; for `read`/`list`, the file or directory path. Reading an image path returns the image itself. |
| `root` | `string` or `string[]` | no | File/dir root, workspace-relative or absolute. Search accepts multiple roots; `read`/`list` require a single root. Defaults to `.`. |
| `target` | `content`, `path`, `read`, or `list` | no | Operation. Defaults to content search. |
| `regex` | `boolean` | no | Treat search `pattern` as a regular expression. Defaults to `true`; set `false` for literal search. |
| `path_scope` | `path` or `basename` | no | For path search, match the full relative path or only file basenames. Defaults to `path`. |
| `glob` | `string` or `string[]` | no | Include only files matching the glob or globs. |
| `exclude` | `string` or `string[]` | no | Exclude files matching the glob or globs. |
| `mode` | `files`, `snippets`, or `count` | no | Search detail level. Defaults to `snippets` when `context_lines > 0`; otherwise `files`. |
| `context_lines` | `integer` | no | Nearby lines to include before and after each snippet match. Defaults to `0`; capped at `20`. |
| `limit` | `integer` | no | Maximum matches/list entries/read lines. Defaults to `50`; capped at `1000`. |
| `cursor` | `integer` or `string` | no | Cursor from a previous truncated search/list result. |
| `start_line` | `integer` | no | First line for `target: "read"`. Defaults to `1`. |

Paths outside the workspace are allowed for `root` and `pattern` (absolute paths or `..`).

Search content:

```json
{
  "pattern": "UserService",
  "regex": false,
  "glob": "*.py",
  "limit": 20
}
```

Read a text file:

```json
{
  "pattern": "src/app.py",
  "target": "read",
  "start_line": 20,
  "limit": 80
}
```

List one directory level:

```json
{
  "pattern": "src",
  "target": "list",
  "limit": 100
}
```

View an image:

```json
{
  "pattern": "docs/screenshot.png",
  "target": "read"
}
```

::: tip
Use `target: "path"` for filename/path discovery and `target: "list"` for one-level directory inspection. Use `mode: "snippets"` with `context_lines` when nearby code is needed. The tool intentionally does not expose mixed `content_or_path`, backend, case, or result-format controls.
:::

Text output format:

- `No Match` means no result.
- `-- more: cursor=N` means repeat with that `cursor` for the next page.
- Search `files` mode returns matching file paths.
- Search `count` mode returns `path xN`, where `N` is the match count.
- Search `snippets` mode returns `path:line:text` or groups context under file headings.
- Read mode returns plain text without line-number prefixes.
- List mode returns compact one-level entries; directories end with `/`.

Project skill activation also uses `explore_workspace` with `target: "read"` to load discovered `.agents/skills/*/SKILL.md` files.

Supported image formats are PNG, JPEG, WEBP, HEIC, and HEIF, with a 20 MB limit. A file is read as an image when its extension is `.png`, `.jpg`, `.jpeg`, `.webp`, `.heic`, or `.heif`, or when its content is one of those formats; the MIME type is always detected from file content. For those files, `explore_workspace` read returns compact metadata (`path`, `mime_type`, `byte_count`) to the transcript and keeps the image payload in provider-native multimodal content blocks instead of embedding it into plain text.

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

## Parallel Tool Execution

`pbi-agent` executes tool calls through a `ThreadPoolExecutor` when more than one tool call is returned and `--max-tool-workers` is greater than `1`.

| Setting | Effect |
| --- | --- |
| `--max-tool-workers 1` | Force serial tool execution |
| `--max-tool-workers 4` | Default parallel worker count |
| multiple tool calls + workers > 1 | Execute concurrently and return results in call order |

::: tip
Parallelism is runtime-wide, not provider-specific. The provider decides how to represent tool calls, but actual execution happens in the shared tool runtime.
:::
