---
title: 'CLI Reference'
description: 'Commands, global options, and runtime defaults for pbi-agent.'
---

# CLI Reference

`pbi-agent` uses `argparse`, so `-h` and `--help` are available at the root and on every subcommand. `--doc` is available at the same levels and prints a long-form Markdown guide.

::: tip
If you run `pbi-agent` without a command, the CLI inserts `web` automatically. Global-option-only invocations such as `pbi-agent --verbose` therefore launch the browser UI. Runtime provider/model flags such as `--api-key` are rejected with `web`, including this implicit `web`.
:::

## Built-in Guides (`--doc`)

Every level of the CLI has a built-in usage guide: the root (`pbi-agent --doc`) and every command and subcommand at any depth (`pbi-agent <command> [<subcommand> ...] --doc`). Each guide covers purpose, usage, options, examples, workflows, related commands and pitfalls. Parent guides list their subcommands and the `--doc` command for each one, and the root guide covers global options, settings resolution and an index of all commands, so an agent can learn any part of the CLI from the terminal.

- Output is plain Markdown on stdout, with no colors and no pager, and the command exits `0`.
- `--doc` behaves like `--help`: it exits during argument parsing, so missing required arguments are ignored (`pbi-agent run --doc` needs no `--prompt`). It starts no server, makes no provider or network calls, writes no config, and works without saved config or API keys.
- `pbi-agent --doc` prints the root overview; it does not start `web`.
- Aliases show the guide of their target: `pbi-agent update --doc` prints the `upgrade` guide.
- Put `--doc` after the deepest command name. `pbi-agent --doc run` prints the root guide, not the `run` guide.
- Subcommands accept abbreviated long options, so `--d` is ambiguous where a command also has `--dev`, `--detach` or `--disable` (`web`, `sandbox`, `sandbox web`, `channels telegram configure`). Spell options out.

```bash
pbi-agent --doc
pbi-agent config providers create --doc
pbi-agent run --doc > run-guide.md
```

## Global Options

| Flag | Env Var | Default | Description |
| --- | --- | --- | --- |
| `--provider` | `PBI_AGENT_PROVIDER` | `openai` | LLM provider backend: `openai`, `azure`, `chatgpt`, `github_copilot`, `xai`, `google`, `google_gcp`, `anthropic`, or `generic`. |
| `--profile-id` | `PBI_AGENT_PROFILE_ID` | none | Select a saved model profile by ID before explicit CLI and env overrides are applied. |
| `--api-key` | `PBI_AGENT_API_KEY` | none | Shared API key override. If unset, provider-specific fallback env vars are checked. |
| `--model` | `PBI_AGENT_MODEL` | per-provider | Model override for the selected provider. Generic omits `model` when this is unset. |
| `--sub-agent-model` | `PBI_AGENT_SUB_AGENT_MODEL` | per-provider sub-model | Optional model override for `sub_agent`. When unset, child agents use the provider-specific sub-agent default from `config.py`. |
| `--max-tokens` | `PBI_AGENT_MAX_TOKENS` | `16384` | Max output tokens for the selected provider. |
| `--reasoning-effort` | `PBI_AGENT_REASONING_EFFORT` | `medium` | Requested reasoning effort: `low`, `medium`, `high`, or `xhigh`. |
| `--reasoning-summary` | `PBI_AGENT_REASONING_SUMMARY` | `auto` | Summary detail for OpenAI, ChatGPT and Azure OpenAI Responses. Choose `auto`, `concise`, `detailed` or `none`. Gemini Interactions accepts `auto` or `none`. Anthropic adaptive thinking accepts `auto`, `summarized` or `omitted`. |
| `--max-tool-workers` | `PBI_AGENT_MAX_TOOL_WORKERS` | `4` | Maximum parallel workers for tool execution. |
| `--max-retries` | `PBI_AGENT_MAX_RETRIES` | `3` | Maximum retries for transient provider failures and rate limits. |
| `--compact-threshold` | `PBI_AGENT_COMPACT_THRESHOLD` | 80% of the model context window | Auto-compaction token threshold; `0` disables. |
| `--responses-url` | `PBI_AGENT_RESPONSES_URL` | provider-specific | Override the Responses, Interactions, or Vertex endpoint for OpenAI API, ChatGPT, GitHub Copilot, Azure, xAI, Google, or Google Cloud Vertex AI. Ignored by Anthropic and Generic. |
| `--google-cloud-project` | `PBI_AGENT_GOOGLE_CLOUD_PROJECT` | none | Google Cloud project ID for the `google_gcp` provider. |
| `--google-cloud-location` / `--google-cloud-region` | `PBI_AGENT_GOOGLE_CLOUD_LOCATION` / `PBI_AGENT_GOOGLE_CLOUD_REGION` | `global` for derived Vertex endpoints | Google Cloud Vertex AI location for the `google_gcp` provider. |
| `--generic-api-url` | `PBI_AGENT_GENERIC_API_URL` | `https://openrouter.ai/api/v1/chat/completions` | Override the OpenAI-compatible Chat Completions endpoint used by the Generic backend. |
| `--service-tier` | `PBI_AGENT_SERVICE_TIER` | none | OpenAI service tier for request processing: `auto`, `default`, `flex`, or `priority`. Only valid with the OpenAI provider. |
| `--verbose` | none | `false` | Enable verbose logging. |
| `--mcp` | none | `false` | List discovered project MCP servers from `.agents/mcp.json` and exit. |
| `--agents` | none | `false` | List discovered project sub-agents from `.agents/agents/*.md` and exit. |

Saved config is only mutated by `pbi-agent config ...` commands. Runtime entry points such as `run` and `web` resolve settings but do not rewrite saved providers or profiles.

Per-provider model defaults:

| Provider | Default model | Default sub-model |
| --- | --- | --- |
| OpenAI API | `gpt-5.4` | `gpt-5.4-mini` |
| Azure | `gpt-4.1` | `gpt-4.1-mini` |
| ChatGPT subscription | `gpt-5.4` | `gpt-5.4-mini` |
| GitHub Copilot subscription | `gpt-5.4` | `gpt-5-mini` |
| xAI | `grok-4.20` | `grok-4-1-fast` |
| Google | `gemini-3.1-pro-preview` | `gemini-3-flash-preview` |
| Google Cloud Vertex AI | `gemini-2.5-flash` | `gemini-2.5-flash` |
| Anthropic | `claude-opus-4-6` | `claude-sonnet-4-6` |
| Generic | none | none |

## Hidden API-Key Aliases

These flags exist in the parser but are suppressed from help output:

| Flag | Equivalent |
| --- | --- |
| `--openai-api-key` | `--api-key` |
| `--xai-api-key` | `--api-key` |
| `--google-api-key` | `--api-key` |
| `--anthropic-api-key` | `--api-key` |
| `--generic-api-key` | `--api-key` |

## `pbi-agent skills`

List installed project skills or install new ones into `.agents/skills/`.

```bash
pbi-agent skills list
pbi-agent skills add
pbi-agent skills add --skill openai-docs
pbi-agent skills add ./skills/local-skill
pbi-agent skills add owner/private-repo --skill custom-review
```

### `pbi-agent skills list`

Lists the currently installed project-local skills discovered under `.agents/skills/`.

### `pbi-agent skills add [source]`

Installs a skill bundle from the official catalog, a local directory, or a GitHub repository.

- Omitting `source` uses the official `pbi-agent/skills` catalog from `https://github.com/pbi-agent/skills`.
- `pbi-agent skills add` lists the official catalog and exits.
- `pbi-agent skills add --list` also lists candidate skills from the selected source.
- `pbi-agent skills add --skill NAME` installs one named skill from the selected source.
- Explicit multi-skill sources still require `--skill NAME` for installation.

| Option | Default | Description |
| --- | --- | --- |
| `source` | `pbi-agent/skills` when omitted | Local path, GitHub `owner/repo`, GitHub repository URL, or GitHub tree URL. |
| `--skill NAME` | none | Select one skill from a multi-skill source, or install one skill from the default catalog. |
| `--list` | `false` | List candidate skills from the selected source without installing anything. |
| `--force` | `false` | Replace an existing local install under `.agents/skills/<skill-name>`. |

## `pbi-agent commands`

List installed project commands or install reusable command presets into `.agents/commands/`.

```bash
pbi-agent commands list
pbi-agent commands add
pbi-agent commands add --command execute
pbi-agent commands add ./commands/local
pbi-agent commands add owner/private-repo --command repo-review
```

### `pbi-agent commands list`

Lists the currently installed project-local command files discovered under `.agents/commands/`.

### `pbi-agent commands add [source]`

Installs a command preset from the official catalog, a local path, or a GitHub repository.

- Omitting `source` uses the official `pbi-agent/commands` catalog from `https://github.com/pbi-agent/commands`.
- `pbi-agent commands add` lists the official catalog and exits.
- `pbi-agent commands add --list` also lists candidate commands from the selected source.
- `pbi-agent commands add --command NAME` installs one named command from the selected source.
- Explicit multi-command sources still require `--command NAME` for installation.

| Option | Default | Description |
| --- | --- | --- |
| `source` | `pbi-agent/commands` when omitted | Local path, GitHub `owner/repo`, GitHub repository URL, or GitHub tree URL. |
| `--command NAME` | none | Select one command from a multi-command source, or install one command from the default catalog. |
| `--list` | `false` | List candidate commands from the selected source without installing anything. |
| `--force` | `false` | Replace an existing local install under `.agents/commands/<command-name>.md`. |

Public command catalogs are discovered from `commands/*.md` by default. Command files require `name` and `description` frontmatter; the normalized `name` becomes the slash alias and install filename. They may also set `model_profile_id` for that command turn, `allowed_tools` to replace the selected profile's built-in tool visibility, `skills` to scope the skill catalog, and `sub_agents` to scope delegated project agents:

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

Command `allowed_tools` accepts comma-separated built-in tool names: `shell`, `read_media`, `sub_agent` (defaults), `web_search`, `read_web_url`, `browser_use`. `skills` and `sub_agents` are comma-separated scalar lists. See [Project Commands](/customization/commands). If a repository keeps command files under `.agents/commands/`, target that directory explicitly with a local path or GitHub tree URL.

## `pbi-agent agents`

List installed project agents or install reusable sub-agent definitions into `.agents/agents/`.

```bash
pbi-agent agents list
pbi-agent agents add
pbi-agent agents add --agent code-reviewer
pbi-agent agents add ./agents/local
pbi-agent agents add owner/private-repo --agent repo-reviewer
```

### `pbi-agent agents list`

Lists the currently installed project-local agent files discovered under `.agents/agents/`.

### `pbi-agent agents add [source]`

Installs an agent definition from the official catalog, a local path, or a GitHub repository.

- Omitting `source` uses the official `pbi-agent/agents` catalog from `https://github.com/pbi-agent/agents`.
- `pbi-agent agents add` lists the official catalog and exits.
- `pbi-agent agents add --list` also lists candidate agents from the selected source.
- `pbi-agent agents add --agent NAME` installs one named agent from the selected source.
- Explicit multi-agent sources still require `--agent NAME` for installation.

| Option | Default | Description |
| --- | --- | --- |
| `source` | `pbi-agent/agents` when omitted | Local path, GitHub `owner/repo`, GitHub repository URL, or GitHub tree URL. |
| `--agent NAME` | none | Select one agent from a multi-agent source, or install one agent from the default catalog. |
| `--list` | `false` | List candidate agents from the selected source without installing anything. |
| `--force` | `false` | Replace an existing local install under `.agents/agents/<agent-name>.md`. |

Agent files require `name` and `description` frontmatter. They may also set `model_profile_id` for that child run, `allowed_tools` to replace inherited/profile built-in tool visibility, `skills` to scope the child skill catalog, `commands` to include project command prompt components, and `sub_agents` to allow a scoped nested delegation list:

```yaml
---
name: reviewer
description: Review implementation and test coverage.
model_profile_id: reviewer
allowed_tools: shell,read_media
skills: fastapi,shadcn
commands: review
sub_agents: confidence-checker,fixer
---
```

`allowed_tools` accepts comma-separated built-in tool names: `shell`, `read_media`, `sub_agent` (defaults), `web_search`, `read_web_url`, `browser_use`. `skills`, `commands`, and `sub_agents` are comma-separated scalar lists. See [Project Sub-agents](/customization/sub-agents). Public agent catalogs are discovered from `agents/*.md` by default. If a repository keeps agent files under `.agents/agents/`, target that directory explicitly with a local path or GitHub tree URL.

## `pbi-agent kits`

Install a kit: a packaged setup of skills, commands, sub-agents, MCP servers, and instructions. See [Kits](/customization/kits).

```bash
pbi-agent kits add
pbi-agent kits add --kit coding
pbi-agent kits add --kit coding --list
pbi-agent kits add owner/repo
pbi-agent kits add ./kits/powerbi --force
```

### `pbi-agent kits add [source]`

Copies the kit into the current workspace once: skills, commands, and sub-agents into `.agents/`, MCP servers merged into `.agents/mcp.json`, and instructions appended to `AGENTS.md`. Missing `MEMORY.md` files are also created, as with `pbi-agent init`. Items that already exist are kept unless `--force` is set.

- Omitting `source` uses the official `pbi-agent/kits` catalog from `https://github.com/pbi-agent/kits`.
- `pbi-agent kits add` lists the official catalog and exits.
- `pbi-agent kits add --kit NAME` installs one named kit from the selected catalog.
- A source without a `kits/` directory is installed as a single kit.

| Option | Default | Description |
| --- | --- | --- |
| `source` | `pbi-agent/kits` when omitted | Local directory, GitHub `owner/repo`, GitHub repository URL, or GitHub tree URL. |
| `--kit NAME` | none | Select one kit from a catalog that holds several kits. |
| `--list` | `false` | List the kits in a catalog, or show what one kit would install, without writing anything. |
| `--force` | `false` | Replace existing items that the kit also provides. |

## `pbi-agent init`

Create starter `AGENTS.md` and `MEMORY.md` files in the current workspace.

```bash
pbi-agent init
pbi-agent init --force
```

By default, existing files are skipped. Use `--force` or `--overwrite` to replace `AGENTS.md`. Existing `MEMORY.md` files are always kept, even with `--force`, because they hold project state. Commands and sub-agents are not installed; add them with `pbi-agent commands add` and `pbi-agent agents add`.

## `pbi-agent upgrade`

Upgrade `pbi-agent` to the latest release published on PyPI. `pbi-agent update` is an alias.

```bash
pbi-agent upgrade
pbi-agent upgrade --check
```

| Option | Description |
| --- | --- |
| `--check` | Only report whether a newer version is available; do not install. |

`--check` exit codes: `0` when up to date, `100` when an update is available, and `1` when PyPI cannot be reached. The error message includes the underlying network cause.

The command detects how `pbi-agent` was installed and runs the matching upgrade:

| Install method | Upgrade command |
| --- | --- |
| `uv tool install` | `uv tool upgrade pbi-agent` (keeps extras, `--with` packages, and the Python pin from the original install) |
| `pipx install` | `pipx upgrade pbi-agent` |
| `pip` inside a virtual environment | `python -m pip install --upgrade pbi-agent` |

After the installer finishes, the command checks the installed version. If it did not change, for example because the original install pinned a version, the command exits with an error.

The command does not upgrade source installs (editable checkouts, local paths, or git URLs). Update the source checkout and reinstall it instead. If `uv` or `pipx` is not on `PATH`, or the install method cannot be detected, the command prints the manual upgrade command and exits with an error.

On Windows, the running `pbi-agent.exe` and its Python files are locked. The installer therefore runs in a new console window after `pbi-agent` exits, so your shell prompt returns right away. After a successful install it checks the installed version, so a pinned install is reported as a failure instead of an upgrade. In an interactive terminal, the window stays open for 5 seconds after success (press any key to close it sooner) so installer warnings stay readable, and on failure it waits until you press Enter. When `pbi-agent upgrade` runs unattended (scheduled task, CI, redirected input), the window closes without waiting. Wait for it to finish before running `pbi-agent` again.

The startup update notice uses the same detection. It suggests `pbi-agent upgrade` only when that command can run for your install.

## `pbi-agent kanban`

Create and manage Kanban board tasks for the current workspace.

### `pbi-agent kanban create`

Create a task card from a terminal or automation script:

```bash
pbi-agent kanban create \
  --title "Refactor API endpoint" \
  --desc "Improve and optimize the main API endpoint for faster response time." \
  --lane "In Progress"
```

`kanban create` writes a task card to the same local board used by the web UI. It does not start the task automatically; open the web UI or use future Kanban commands to run or move tasks.

| Option | Default | Description |
| --- | --- | --- |
| `--title TITLE` | required | Task title shown on the card. |
| `--desc DESC` | required | Task description/prompt stored on the card. `--description` and `--prompt` are aliases. |
| `--lane LANE` | first board stage | Existing board stage by ID, name, or slugified name. `--stage` and `--state` are aliases. |
| `--project-dir DIR` | `.` | Workspace-relative project directory for future task runs. The directory must exist and stay inside the current workspace. |
| `--session-id ID` | none | Optional existing session ID to associate with the task. |
| `--json` | `false` | Print a machine-readable created-task payload for scripts. |

`--lane` must refer to an existing board stage. Configure custom stages in the web UI before targeting them from the CLI.

### `pbi-agent kanban list`

List task cards for the current workspace:

```bash
pbi-agent kanban list
pbi-agent kanban list --stage "In Progress"
pbi-agent kanban list --json
```

By default, `kanban list` shows tasks from every stage. Use `--stage` to filter by an existing board stage ID, name, or slugified name; `--lane` and `--state` are aliases. The human-readable output prints task details without truncating the prompt, including ID, title, prompt, stage, position, project directory, associated session/profile IDs, run status, timestamps, last result summary, and image attachment count. Use `--json` for a machine-readable array with the same task fields plus serialized image attachment metadata.

| Option | Default | Description |
| --- | --- | --- |
| `--stage STAGE` | all stages | Only show tasks in an existing board stage by ID, name, or slugified name. `--lane` and `--state` are aliases. |
| `--json` | `false` | Print a machine-readable task array for scripts. |

## `pbi-agent schedules`

Run prompts at set times in the current workspace. See [Scheduled Tasks](/scheduled-tasks) for how and when they run.

```bash
pbi-agent schedules create --name "Dependency check" --prompt "List outdated dependencies." --cron "0 9 * * mon-fri"
pbi-agent schedules list
pbi-agent schedules show "Dependency check"
pbi-agent schedules update "Dependency check" --disable
pbi-agent schedules run "Dependency check"
pbi-agent schedules delete "Dependency check"
```

`TASK` is the ID, its first characters, or the exact name. `list`, `show`, `create` and `update` print JSON with `--json`.

| Option of `create` and `update` | Default | Description |
| --- | --- | --- |
| `--name NAME` | required to create | Short name. |
| `--prompt PROMPT` | required to create | What the agent does on each run. |
| `--cron CRON` | required to create | Five cron fields in local time, or a name such as `@daily`. At most every 5 minutes. |
| `--profile-id PROFILE_ID` | active profile | Saved model profile. An empty value goes back to the active one. |
| `--catch-up`, `--no-catch-up` | on | Whether a missed time runs once later. |
| `--max-minutes N` | `60` | Time limit of a run, up to 1440. |
| `--disabled` | `false` | `create` only: save the task switched off. |
| `--enable`, `--disable` | none | `update` only: switch the task on or off. |

`schedules run` works without the web app and exits with 0 when the run is done, 1 when it failed, 2 when it could not start and 130 when it was stopped.

## `pbi-agent config`

Manage the saved internal config file under `~/.pbi-agent/config.json` (or `PBI_AGENT_INTERNAL_CONFIG_PATH` in tests and custom setups).

```bash
pbi-agent config providers create --name "OpenAI Main" --kind openai
pbi-agent config model-profiles create --name analysis --provider-id openai-main --model gpt-5.4
pbi-agent config model-profiles select analysis
```

### `pbi-agent config providers`

Stored providers hold connection-only settings: provider kind, API key, and endpoint overrides.

| Command | Purpose |
| --- | --- |
| `pbi-agent config providers list` | List saved providers. |
| `pbi-agent config providers create --name NAME [--id ID] --kind PROVIDER [--auth-mode api_key|chatgpt_account|copilot_account|xai_account] [--api-key KEY] [--api-key-env ENV] [--responses-url URL] [--generic-api-url URL] [--google-cloud-project PROJECT] [--google-cloud-location LOCATION]` | Create a provider. |
| `pbi-agent config providers update ID [--name NAME] [--kind PROVIDER] [--auth-mode api_key|chatgpt_account|copilot_account|xai_account] [--api-key KEY] [--api-key-env ENV] [--responses-url URL] [--generic-api-url URL] [--google-cloud-project PROJECT] [--google-cloud-location LOCATION]` | Update a provider by ID. |
| `pbi-agent config providers delete ID` | Delete a provider by ID. Deletion fails while any saved model profile still references it. |
| `pbi-agent config providers auth-status ID` | Show stored account-auth status for a provider. |
| `pbi-agent config providers auth-login ID [--method browser|device]` | Run the built-in browser or device login flow for a provider. |
| `pbi-agent config providers auth-refresh ID` | Refresh a stored account session for a provider. |
| `pbi-agent config providers auth-logout ID` | Delete the stored account session for a provider. |
| `pbi-agent config providers auth-import ID --access-token ...` | Import an account session manually. |

::: details Provider auth notes

- `chatgpt_account` is supported by the `chatgpt` subscription provider.
- `copilot_account` is supported by the `github_copilot` subscription provider.
- The built-in `auth-login` flow stores a local account session under the saved provider ID, so it is intended for saved provider/profile workflows rather than one-off `--provider ...` runs.
- ChatGPT `auth-login` defaults to the browser flow and also supports `--method device`; GitHub Copilot supports the device-code flow only.
- GitHub Copilot sessions do not support `auth-refresh`; reconnect by running `auth-login PROVIDER_ID --method device` again.

:::

### `pbi-agent config model-profiles`

Stored model profiles hold runnable model and runtime settings tied to one saved provider.

| Command | Purpose |
| --- | --- |
| `pbi-agent config model-profiles list` | List saved model profiles. |
| `pbi-agent config model-profiles create --name NAME [--id ID] --provider-id PROVIDER_ID [profile options]` | Create a model profile. |
| `pbi-agent config model-profiles update ID [--name NAME] [--provider-id PROVIDER_ID] [profile options]` | Update a model profile by ID. |
| `pbi-agent config model-profiles delete ID` | Delete a model profile by ID. |
| `pbi-agent config model-profiles select ID` | Set the active model profile used when `--profile-id` and `PBI_AGENT_PROFILE_ID` are absent. |

Profile options: `--model`, `--sub-agent-model`, `--reasoning-effort`, `--reasoning-summary`, `--max-tokens`, `--service-tier`, `--allowed-tools`, `--max-tool-workers`, `--max-retries`, and `--compact-threshold`.

Use `pbi-agent config model-profiles update ID --clear-reasoning-summary` to restore the default.

`--allowed-tools` accepts comma-separated built-in tool names (`shell`, `read_media`, `sub_agent` (defaults), `web_search`, `read_web_url`, `browser_use`, `computer`) and stores the profile's tool visibility. When unset, the three core tools are available for the profile; when set, only the listed names are advertised and executable. See [Model Profiles](/model-profiles#profile-tool-visibility).

### `pbi-agent config user-profile`

Manage the same profile as **Settings → Profile** across all workspaces. These commands do not change personal memory or model profiles.

| Command | Purpose |
| --- | --- |
| `pbi-agent config user-profile show [--json]` | Display all five fields as text or JSON. |
| `pbi-agent config user-profile set [fields]` | Replace only the supplied fields. Supply at least one. |
| `pbi-agent config user-profile reset [--yes]` | Clear all five fields. Use `--yes` to skip confirmation or run non-interactively. |

Use `--name` (alias `--preferred-name`) and `--role` for single-line values, `--about` for background, `--preferences` for how the agent should reply, and `--instructions` for how it should act. Values are trimmed. An empty or whitespace-only value clears that field.

```bash
pbi-agent config user-profile set --name Alex --role Engineer
pbi-agent config user-profile set --preferences "Keep replies brief" --instructions-file rules.txt
pbi-agent config user-profile set --about-file - < about.txt
pbi-agent config user-profile set --role ""
pbi-agent config user-profile show --json
```

`--about-file`, `--preferences-file` and `--instructions-file` read UTF-8 from a file or from stdin (`-`). Use stdin for only one field. Do not supply both text and a file for the same field.

### `pbi-agent config computer`

Limits for the `computer` tool. Model profiles turn the tool itself on. See [Computer Use](/computer-use).

| Command | Purpose |
| --- | --- |
| `pbi-agent config computer show` | Print the limits and whether the desktop is ready. |
| `pbi-agent config computer set [--full-screen on|off] [--blocked-apps APPS]` | Change the limits. `APPS` is a comma-separated list that replaces the saved one. |

## `pbi-agent web` (default)

Serve the browser-based UI through the FastAPI web server.

```bash
pbi-agent web --host 127.0.0.1 --port 7424
```

| Option | Default | Description |
| --- | --- | --- |
| `--host` | `127.0.0.1` | Host interface to bind. |
| `--port` | `7424` | Port to bind. Valid range: `1-65535`. |
| `--dev` | `false` | Enable web development mode. |
| `--title` | none | Optional browser title for the served app. |
| `--url` | none | Optional public URL for reverse-proxy or externally published setups. |

::: details URL behavior
When `--url` is omitted, the browser target is derived from `--host` and `--port`. Wildcard binds such as `0.0.0.0` and `::` are converted to loopback URLs for browser launch.
:::

::: warning Host names and other websites
The server refuses requests from other websites, and requests under a host name it does not know. `localhost`, IP addresses and the `--host` name always work. For any other name, such as a reverse proxy or `my-mac.local`, pass it with `--url`. This is not a login: whoever can reach the server can use the agent.
:::

The browser session UI also supports interactive input shortcuts such as `@file` mentions, `!` shell command mode, built-in slash commands like `/skills` and `/compact`, and project slash commands from `.agents/commands/`.

See [Session Commands](/session-commands) for the complete interactive command reference.

## `pbi-agent sandbox`

Run the whole agent inside a Docker Desktop Linux container with the current repository mounted under a per-repository path below `/workspace`. The host `~/.pbi-agent` directory is created if needed and mounted into the container so saved config, profiles, sessions, Kanban tasks, and run history are shared with non-sandbox runs.

The internal `/workspace/<id>` path is used only for execution inside the container. Workspace identity and the web UI workspace label use the real host path, so the same folder has the same history and board with or without sandbox.

When available, standard host Git and GitHub account files are mounted read-only into the sandbox user's home: `~/.gitconfig`, `~/.config/git`, `~/.git-credentials`, `~/.ssh`, and `~/.config/gh`. This lets sandbox Git commands reuse the user's normal identity and common GitHub auth setup without exposing the whole host home directory.

The sandbox home volume backs `/home/pbi` for each repository, aside from the explicit nested host config and Git/GitHub account mounts described above. User-local installers may write under `/home/pbi` and the standard XDG locations such as `/home/pbi/.config`, `/home/pbi/.local`, and `/home/pbi/.cache`; delete the project-scoped sandbox home volume to reset old or broken installed tools. Runtime `apk add` is intentionally unavailable in the default non-root/read-only sandbox; use a custom image via `--image` when extra system packages are required.

```bash
pbi-agent sandbox web
pbi-agent sandbox -d web
pbi-agent sandbox run --prompt "Summarize this repository."
pbi-agent sandbox --env-file .env.sandbox --read-only-repo run --prompt "Review without edits."
```

| Option | Default | Description |
| --- | --- | --- |
| `--image` | `pbi-agent-sandbox:<version>` | Sandbox image name. |
| `--env-file` | none | Env file to pass to Docker for provider credentials and runtime config. |
| `--rebuild` | `false` | Rebuild the local sandbox image before running. |
| `--read-only-repo` | `false` | Mount the repository read-only inside the container. |
| `-d`, `--detach` | `false` | Run the sandbox container in the background. |

`sandbox web` accepts the normal web options. The wrapper opens the browser from the host, publishes the container web server to `127.0.0.1:<port>` on the host, and runs the server on `0.0.0.0:<port>` inside the container with container-side browser launch disabled.

With `--detach`, Docker prints the started container id and the CLI returns after the host browser launch check. Stop the detached container with `docker stop <container-id>`.

`sandbox run` accepts the normal one-shot run options: `-p`/`--prompt`, `--image`, `--project-dir`, `--session-id`, `--include-tool-history`, and `--show-steps`.

See [Docker Sandbox](/sandbox) for setup, storage, and security details.

When `pbi-agent` is installed from PyPI, the sandbox image is built from a Dockerfile bundled in the installed package. The CLI passes its installed package version into Docker and installs the matching `pbi-agent` PyPI version inside the container. It does not use a Dockerfile from the target repository.

## `pbi-agent run`

Execute a single prompt turn and exit.

```bash
pbi-agent run --prompt "Summarize the main modules in this repository."
pbi-agent run --prompt "Read the text in this image." --image ./general_ocr_002.png
```

| Option | Default | Description |
| --- | --- | --- |
| `-p`, `--prompt` | required | User prompt to send to the agent. |
| `--image` | repeatable, none by default | Attach a local workspace image to the prompt. Paths must stay inside the workspace. |
| `--session-id ID` | none | Resume a previous saved session by ID. |
| `--include-tool-history` | `false` | With `--session-id`, also include prior tool calls, tool arguments, tool results, and useful tool errors in the resumed model context. |
| `--show-steps` | `false` | Display all intermediate steps (welcome panel, thinking, tool calls, sub-agents, usage). Without it, only the final assistant response is printed, followed by `session_id=...`. |
| `--allow-browser-use` / `--allow-computer` | off | Pre-approve each tool separately for this session only with explicit user consent. Does not change visibility or override a refusal. |
| `--allowed-tools NAMES` | profile/default | Comma-separated built-in tool names for this run: `shell`, `read_media`, `sub_agent` (defaults), `web_search`, `read_web_url`, `browser_use`, `computer`. Replaces the selected profile's tool visibility for the run. |

By default, resumed CLI runs include prior user and assistant messages only. Use
`--include-tool-history` when the next prompt depends on previous tool-assisted
work:

```bash
pbi-agent run --session-id SESSION_ID --include-tool-history --prompt "Continue from the files you inspected."
```

## Image Input Support

Supported image formats are PNG, JPEG, WEBP, HEIC and HEIF, detected from file content, up to 20 MB per image.

| Provider | Explicit image attachments (`--image`, `/image add`) | `read_media` image read |
| --- | --- | --- |
| OpenAI API | yes | yes |
| Azure | yes | yes |
| ChatGPT subscription | yes | yes |
| GitHub Copilot subscription | yes | yes |
| Google | yes | yes |
| Google Cloud Vertex AI | Gemini models only | Gemini models only |
| Anthropic | yes | yes |
| xAI | no | no |
| Generic | no | no |

For unsupported providers, image input fails fast with a clear error.

::: warning
`skills`, `commands`, `agents`, `sessions`, and `config` do not resolve provider settings or require an API key. Runtime commands still validate provider configuration before they start the session.
:::
