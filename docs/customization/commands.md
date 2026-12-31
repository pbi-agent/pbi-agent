---
title: 'Project Commands'
description: 'Create reusable project slash commands from .agents/commands Markdown files.'
---

# Project Commands

`pbi-agent` supports project-local command presets. The model reads their
instructions from Markdown files under `.agents/commands/`, with each
file's frontmatter `name` becoming a slash command such as `/review`.

## Manage commands from the web UI

Open **Settings → Project → Commands**. The add dialog can browse the official
catalog or install from a GitHub owner/repo, GitHub URL/tree URL, or server-side
local path. Installed commands are available from the composer command menu
immediately.

## Manage commands from the CLI

```bash
pbi-agent commands add
pbi-agent commands add --command execute
pbi-agent commands add ./commands/local
pbi-agent commands add owner/private-repo --command repo-review
```

Omitting `source` uses the official `pbi-agent/commands` catalog from
`https://github.com/pbi-agent/commands` and lists the available entries.
Explicit multi-command sources still require `--command <name>` when installing.

## Local file layout

Supported local install root:

- `.agents/commands/*.md`

Each command file must include YAML frontmatter with at least `name` and
`description`. It may also include:

- `model_profile_id` to use a specific saved profile for that command turn.
- `allowed_tools` to replace the selected profile's built-in tool visibility for
  that command turn.
- `skills` to limit the skill catalog for that command turn to a
  comma-separated list of project skill names.
- `sub_agents` to limit delegated project sub-agents for that command turn to a
  comma-separated list of project sub-agent names.
- `step` to offer the command as a [git step](#git-steps) in the web UI.

```yaml
---
name: reviewer
description: Review implementation and test coverage.
model_profile_id: reviewer
allowed_tools: shell,read_media
skills: fastapi,shadcn
sub_agents: confidence-checker,fixer
---
```

### Git steps

`step` puts a command into the Changes view of the web UI:

| `step` | Where the command appears |
| --- | --- |
| `commit`, `push`, `request`, `merge` | As the next step, instead of the built-in one |
| `menu` | In the **More** menu, next to the other git actions |

```yaml
---
name: send-to-review
description: Send the branch to our review tool.
step: request
---
```

The button is labeled with the name, here **Send to review**. It puts
`/send-to-review` into the prompt box. This way a team can follow its own
process, such as another review tool, ticket numbers, or a changelog. If several
commands name the same step, the first by file name is used. Unknown values are
ignored.

Remote public catalogs are discovered from:

- `commands/*.md`

If a source repository keeps command files under `.agents/commands/`, target
that directory explicitly with a local path or GitHub tree URL.

## Slash command behavior

At runtime, project commands are discovered from `.agents/commands/*.md`. The
normalized frontmatter `name` becomes the slash alias, and the model is told to read
the command file when a message starts with that alias. Keep `shell` enabled so
the model can read the file. The system prompt lists aliases and file paths,
not command bodies. Invoking a command adds no per-turn instructions to it. Profile, tool, skill and sub-agent
overrides apply only to the invocation. Reserved built-in local commands such as `/skills`, `/mcp`, `/agents`,
`/reload`, `/status`, and `/compact` still take precedence. See
[Session Commands](/session-commands) for how slash commands behave in
interactive sessions.

## Command tool visibility

`allowed_tools` uses comma-separated tool names, not groups. Defaults are `shell`, `read_media`, and `sub_agent`. Web tools are independent opt-ins: `web_search`, `read_web_url`, `browser_use`. `computer` works here only if the selected profile has it too. Shell access includes edits.

If `allowed_tools` is omitted, the command turn uses the selected profile's tool
visibility. If it is present, it replaces the selected profile's allow-list for
that command turn only; later non-command turns keep the session's selected
profile.

Use [Interactive mode](/interactive-mode) in chat for clarification. Do not include `interact` in frontmatter. MCP tools are independent.

See [Built-in Tools](/tools#availability-controls) for full availability
semantics and precedence.

## Scoped skills and sub-agents

`skills` and `sub_agents` turn a command into a composable prompt preset with a
scoped catalog.

When `skills` is omitted, the command turn keeps the normal project skill
behavior: all enabled project skills are available, plus explicitly mentioned
disabled skills when supported by the current context. When `skills` is present,
only those configured skills are advertised. Missing or disabled configured
skills are soft references: `pbi-agent` prints a CLI warning and omits them from
the catalog. The command needs `shell` to load each `SKILL.md`.

When `sub_agents` is omitted, the command turn keeps the normal delegation
behavior: the built-in `default` child agent plus enabled project sub-agents are
available. When `sub_agents` is present, the `sub_agent` tool is scoped to that
exact project-agent list, `agent` becomes required, and the built-in
`default` child agent is not exposed for that command turn. Missing or disabled
configured sub-agents are configuration errors when the runtime builds the
scoped catalog.

To use scoped delegation, the command must have access to the `sub_agent` tool either through its own `allowed_tools` value or through the selected model
profile. For example:

```yaml
---
name: review-with-checks
description: Review changes and delegate confidence checks.
allowed_tools: shell,read_media,sub_agent
sub_agents: confidence-checker
---
```

Frontmatter list fields use comma-separated scalar values only, not YAML arrays.
