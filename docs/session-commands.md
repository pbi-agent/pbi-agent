---
title: 'Session Commands'
description: 'Interactive web session commands, composer shortcuts, file mentions, shell mode, and slash commands.'
---

# Session Commands

Session commands are input shortcuts handled by the interactive browser session. Some run locally without a model request, while others transform the next user turn before it is sent to the model.

This page is separate from the [CLI Reference](/cli) and the [Built-in Tools](/tools): CLI commands are terminal entry points such as `pbi-agent run`, and built-in tools are model-callable functions such as `shell` and `read_media`.

## Quick reference

| Syntax | Scope | What it does |
| --- | --- | --- |
| `@path/to/file` | Web session prompt | References a workspace file; autocomplete opens after `@`. |
| `@path/to/image.png` | Web session prompt | References an image file and attaches it to the next turn when the provider supports images. |
| `!command` | Web session prompt | Runs a workspace shell command directly, without a model request. |
| `/skills` | Web and interactive runtime | Shows discovered project skills. |
| `/mcp` | Web and interactive runtime | Shows discovered project MCP servers. |
| `/agents` | Web and interactive runtime | Shows discovered project sub-agents. |
| `/init` | Web and interactive runtime | Creates starter `AGENTS.md`, `TODO.md`, and `MEMORY.md` files. |
| `/reload` | Web and interactive runtime | Reloads workspace instructions, project catalogs, non-MCP tools, and the web file-mention cache. |
| `/status` | Web UI | Opens a visual session usage report without calling the model or adding a chat message. |
| `/compact` | Web and interactive runtime | Summarizes the current live session into compact context for future turns. |
| `/<command-name>` | Web and interactive runtime | Applies a project command from `.agents/commands/*.md` to the current turn. |
| <kbd>Ctrl</kbd>+<kbd>Space</kbd> | Web session composer | Starts or stops microphone dictation when a speech-to-text provider is configured. |
| Paste over 100 characters | Web session composer | Holds the pasted text as a snippet card instead of inserting it; see [Pasted text snippets](#pasted-text-snippets). |
| <kbd>Ctrl</kbd>/<kbd>Cmd</kbd>+<kbd>Shift</kbd>+<kbd>V</kbd> | Web session composer | Pastes the clipboard text inline, whatever its length. |
| <kbd>Esc</kbd> <kbd>Esc</kbd> | Web session composer | Removes the most recently pasted snippet card. |
| <kbd>Ctrl</kbd>/<kbd>Cmd</kbd>+<kbd>Z</kbd> | Web session composer | Right after a paste that became a snippet card, removes that card. |

::: tip
In the web composer, type `/` at the start of the message to search available slash commands. Type `@` in a normal prompt to search workspace files.
:::

## File mentions with `@`

Use `@` to reference files from the workspace in a normal prompt:

```text
Summarize @docs/providers.md and compare it with @docs/cli.md
```

The web UI searches the workspace file index as you type after `@`. Selecting a suggestion inserts the path with spaces escaped, for example `@notes/product\ plan.md`.

When the message is submitted, pbi-agent expands valid mentions before sending the turn:

- The visible `@` prefix is removed from the model-facing text.
- Referenced paths are recorded on the message for the session timeline.
- Missing workspace files produce a warning instead of silently attaching nothing.
- Email-like text is ignored, so `person@example.com` is not treated as a file mention.

### Image mentions

Image file mentions use the same `@` syntax:

```text
What changed in @screenshots/before.png compared with @screenshots/after.png?
```

Supported image suffixes are `.png`, `.jpg`, `.jpeg`, and `.webp`. Image mentions are attached to the model turn when the active provider supports explicit image input. If the provider does not support images, the UI drops the image attachment and shows a warning.

::: warning
File mentions are expanded only for normal prompts. Inputs that start with `/` are treated as slash commands, and inputs that start with `!` are treated as shell commands, so their `@` text is not expanded.
:::

## Shell command mode with `!`

Start a web composer input with `!` to run a shell command locally:

```text
!uv run pytest -q --tb=short -x tests/session/
```

Shell command mode:

- Strips the leading `!` and sends the remaining text to the web session shell endpoint.
- Runs in the workspace through the same shell implementation used by the model-facing `shell` tool.
- Shows the command and output in the session timeline.
- Persists the user command and shell output if the live session is already bound to a saved session.
- Does not call the model.
- Does not allow image attachments.

::: danger
Shell commands can modify files or run arbitrary workspace commands. Review commands before pressing Enter.
:::

## Built-in slash commands

Slash commands must start at the beginning of the input. Built-in local slash commands are handled by the session runtime and do not call the model.

### `/skills`

Shows the project skills discovered from `.agents/skills/*/SKILL.md`. Use this to verify which skill descriptions are currently visible to the model.

### `/mcp`

Shows MCP servers discovered from `.agents/mcp.json`, including their configured transport. MCP tool definitions are loaded when the provider starts.

### `/agents`

Shows project sub-agent definitions discovered from `.agents/agents/*.md`. These are the `agent` choices available to the model-facing `sub_agent` tool.

### `/init`

Creates starter `AGENTS.md`, `TODO.md`, and `MEMORY.md` files without calling the model, refreshes the active provider initialization, and reports whether each file was created, overwritten, or skipped.

By default, existing files are skipped. Use `/init --force` or `/init --overwrite` to replace `AGENTS.md`. Existing `TODO.md` and `MEMORY.md` files are always kept, even with `--force`, because they hold project state.

### `/reload`

Reloads the active provider initialization for future model turns. It refreshes:

- `INSTRUCTIONS.md`
- `AGENTS.md`
- project skill catalogs
- project sub-agent catalogs
- non-MCP tool definitions
- the web `@file` mention cache

`/reload` does not reload `.agents/mcp.json` or already-started MCP server tool catalogs. Restart the session after changing MCP configuration.

### `/status`

In the browser chat input, submit `/status` to open the current session report.
It shows total tokens and estimated USD cost, input/output/reasoning and cache
metrics, the main-agent/sub-agent split, current context against the compaction
threshold, and recorded run/API/tool/error counts. Sub-agent usage is already
included in session totals. Reasoning is reported separately and is not added to
the backend's total again. Cost is an estimate, not an invoice; models without
known pricing may show zero cost.

The report uses existing session data and makes no model request. Before the first
response, usage is shown as unavailable rather than as a measured zero.

### `/compact`

Compacts the current live session by asking the active provider to summarize the useful conversation context. Future turns continue from that summary instead of the full older transcript.

Use `/compact` when a long session is approaching the model context limit, after large tool-output bursts, or before switching to a new subtask in the same session.

If no saved session context exists yet, pbi-agent reports that there is no active context to compact.

## Project slash commands

Project command presets live in:

```text
.agents/commands/*.md
```

Each command file requires YAML frontmatter with the same `name` and `description` shape used by project skills. The command `name` is normalized into the slash alias, and the Markdown body is used as the command instructions:

```md
---
name: fastapi
description: FastAPI best practices and conventions. Use when working with FastAPI APIs and Pydantic models for them.
model_profile_id: analysis
allowed_tools: shell,read_media,web_search
skills: fastapi
sub_agents: api-reviewer
---

# FastAPI mode

Apply FastAPI conventions before changing API code.
```

For example:

| Frontmatter `name` | Slash alias |
| --- | --- |
| `plan` | `/plan` |
| `review` | `/review` |
| `fix-review` | `/fix-review` |

When the user starts a turn with a project command alias, the model is instructed to read the command file. The same alias-to-file list is available on later turns. The user text is still sent as the turn prompt, so you can include details after the alias:

```text
/plan Add OAuth device-flow support to provider auth
```

Use optional `model_profile_id` to force a specific saved model profile whenever the command is submitted from the web UI. The profile id is normalized the same way as saved profile ids. If the command sets `model_profile_id`, the command turn uses that profile instead of the profile currently selected under the prompt box. The selected default/profile is not changed for future non-command turns.

Use optional `allowed_tools` to replace the selected profile's built-in tool
visibility for that command turn. Use exact [built-in tool names](/tools#availability-controls). For example, `allowed_tools: shell` enables commands (including file edits). Interactive mode in chat separately controls clarification.

Use optional `skills` to scope the command turn to a comma-separated list of
project skills. Missing or disabled configured skills print a warning and are
omitted. Use optional `sub_agents` to scope delegated project agents for the
command turn. When `sub_agents` is present, the `sub_agent` tool requires
`agent` and does not expose the built-in `default` child agent.

Project slash commands are model turns, unlike built-in local commands such as `/skills` and `/compact`.

Reserved built-in aliases take precedence and cannot be defined by project command files:

- `/skills`
- `/mcp`
- `/agents`
- `/reload`
- `/status` (browser UI)
- `/compact`

::: tip
Install reusable command presets with `pbi-agent commands add`, or add Markdown files directly under `.agents/commands/`.
:::

## File uploads from the composer

Use **Attach files** to send any file type. The composer copies files to temporary storage and gives the agent their paths without adding those paths to your visible message. Sent files appear in chat history. Select a supported file to preview it, or use the download button. After maintenance removes a file, its name remains in history.

Clipboard images still use the provider’s image input when supported.

Right after attaching files or pasting images, press <kbd>Ctrl</kbd>+<kbd>Z</kbd> (<kbd>Cmd</kbd>+<kbd>Z</kbd> on macOS) in the input to detach everything you just added. Press <kbd>Esc</kbd> twice quickly to detach the most recent file or pasted snippet, one at a time.

File uploads cannot be combined with `!` shell command mode.

## Pasted text snippets

When you paste text longer than the paste snippet limit into the web composer, the text is not inserted into the input. It becomes a snippet card shown above the input, so the input stays clean for your own message. The default limit is 100 characters: a paste of exactly 100 characters or less is inserted as usual.

- Each card shows a short preview (the first non-empty line, cut to 80 characters) and the size, for example `1,234 characters · 12 lines`.
- Click a card to open the full pasted text in a dialog. Use the card's remove button to drop the snippet before sending.
- From the input, press <kbd>Esc</kbd> twice quickly to remove the most recent snippet or attached file. Repeat to remove earlier ones. Typed text stays. If a suggestion or follow-up menu is open, the first <kbd>Esc</kbd> only closes it.
- Press <kbd>Ctrl</kbd>+<kbd>Z</kbd> (<kbd>Cmd</kbd>+<kbd>Z</kbd> on macOS) right after pasting to remove the new card. Once you change the draft again, the shortcut undoes typing as usual.
- You can paste several snippets into one message. They are kept in paste order.
- A message can hold only snippets, with no typed text. Snippets are also sent with queued follow-ups.

On send, the snippets are appended after your typed text, each in its own tag, so the model can tell pasted context apart from what you wrote:

```text
Why does this test fail?

<pasted_text index="1">
...first pasted text...
</pasted_text>
<pasted_text index="2">
...second pasted text...
</pasted_text>
```

The pasted text is sent as is. In the chat timeline, these blocks are shown as snippet cards again, which you can open to read the full text.

Press <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>V</kbd> (<kbd>Cmd</kbd>+<kbd>Shift</kbd>+<kbd>V</kbd> on macOS) to paste the text inline instead, whatever its length. The shortcut is detected from the keyboard, so a paste from the browser context menu always follows the limit. The shortcut has been checked in Chromium-based browsers; Safari's handling of <kbd>Cmd</kbd>+<kbd>Shift</kbd>+<kbd>V</kbd> is not verified.

Pastes made while the input is in `!` shell command mode stay inline, and a `!` shell command cannot be sent with snippets attached. Like reply snippets and pending images, snippets are cleared when you leave the session page before sending.

To change the limit, open **Settings > Appearance** and edit **Paste snippet limit**. Set it to `0` to turn snippets off. The value is stored in this browser only (`localStorage`), not in `~/.pbi-agent/config.json`, so each browser keeps its own limit.

## Voice dictation

When a speech-to-text provider is configured, the web composer shows a
microphone button while the input is empty. Click it or press
<kbd>Ctrl</kbd>+<kbd>Space</kbd> to record, then click or press the shortcut
again to stop and transcribe. The transcript is inserted into the composer
before you send the message.

See [Speech-to-text](/speech-to-text) for provider setup and troubleshooting.

## Related references

- [CLI Reference](/cli) for terminal commands and flags.
- [Built-in Tools](/tools) for model-callable function tools.
- [Speech-to-text](/speech-to-text) for dictation setup and provider details.
- [Customization](/customization/) for `INSTRUCTIONS.md`, `AGENTS.md`, project skills, project commands, sub-agents, and MCP setup.
