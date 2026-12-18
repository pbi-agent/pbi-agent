# AGENTS.md

This file provides guidance to Coding Agent when working with code in this repository.

## Project Summary

**pbi-agent** is a local CLI and browser-based coding agent for multi-domain workspace tasks. It supports project-local skills, commands, sub-agents, MCP tool integration, and provider backends including OpenAI, xAI, Google Gemini, Anthropic, and generic OpenAI-compatible endpoints. Provider HTTP calls must use `urllib.request`. The default branch is `master`.

## Workflow

- Do not commit, push, merge, or open PRs unless explicitly asked.
- Stop after local changes; leave Git steps to the user.
- Shell commands run from the workspace root by default; use relative paths and avoid `cd /full/workspace/path && ...` prefixes unless a task explicitly requires changing directories.
- When invoking Python directly in shell commands, use `python3` instead of `python`.
- Use the `gh` CLI for GitHub work; do not call the GitHub API with `curl`.
- Prefer `gh ... --json ...` for `pr view` / `issue view`; plain `gh pr view` and `gh issue view` can fail here because of the deprecated `projectCards` query.

## Common Commands

```bash
uv run pytest                       # addopts already sets -q --tb=short -x
uv run pytest tests/test_cli.py
uv run pytest tests/test_cli.py::DefaultWebCommandTests::test_main_defaults_to_web_for_global_options_only
uv run pytest -m slow
bun run test:web
bun run test:web:watch
uv run ruff check .
uv run ruff format .
uv run basedpyright
bun run lint
bun run lint:fix
bun run typecheck
uv build
bun run web:build
bun run docs:build
uv run pbi-agent --help
uv tool install --reinstall .
```

## Memory

- Memory holds what a future session cannot recover from the repo or config: decisions and why, tested rules, traps, current focus, open follow-ups.
- `MEMORY.md` is a short index preloaded into the agent (first 200 lines / 25 KB); put topic detail in `.agents/memory/<topic>.md` and link it.
- Write when asked or clearly worth remembering; edit in place, delete stale entries; tag `[verified YYYY-MM-DD]` or `[unverified]`.
- Check relevant memory before acting; re-check unverified or old entries. Only the main agent edits memory; sub-agents report candidate notes.
- `MEMORY.md` index: compact, edited in place; durable facts only (stable conventions, key decisions, reusable validation patterns, active follow-ups, artifacts that matter beyond one task).
- Daily log: a `## Daily Log` section at the end of `MEMORY.md`, append-only within the active day under one `### YYYY-MM-DD` heading. Keep it short; it counts toward the preload cap. After each implementation, append one short entry: what changed, validation, next context if needed.
- On the first substantive task of a new day, distill the previous day's log: move durable facts into the `MEMORY.md` index sections or `.agents/memory/` topic pages, delete that day's entries, then start the new day's heading.
- Past sessions: SQLite `~/.pbi-agent/sessions.db` (`PBI_AGENT_SESSION_DB_PATH` overrides). Query read-only (`python3`, `sqlite3.connect("file:<path>?mode=ro", uri=True)`); never write. `sessions(session_id, directory, title, updated_at)` with `directory` = lowercased absolute workspace path; `messages(session_id, role, content, created_at)`; `observability_events(session_id, event_type, tool_name, tool_input_json, tool_output_json, error_message)` (large). Use `?` params, narrow columns, `substr`, `LIMIT`.

## TODO

- Keep a checklist in `TODO.md`. Tick each item when it’s done, and add anything new you find.
- `TODO.md` holds only the current session's items. On the first task of a session, clear all previous items (finished or not; durable follow-ups belong in `MEMORY.md` or the task record) and start fresh. Within a session, append and update; never overwrite items added earlier in the same session.
- Bullets: `- [ ]` pending, `- [>]` in progress, `- [x]` done, `- [!]` blocked, `- [-]` dropped. Keep it updated.

## Communication

- Be concise; state the approach before non-trivial edits.
- After work, summarize: what changed, files touched, validation (or why skipped), remaining risk, next steps.

## Architecture Snapshot

- Entry point: `src/pbi_agent/__main__.py` calls `src/pbi_agent/cli.py`.
- CLI commands: `web`, `run`, `sessions`, `config`, `skills`, `commands`, and `agents`. When no command is provided, the CLI defaults to `web`.
- `pbi-agent web` uses saved web settings/profile resolution; provider/model runtime flags are for `run`, not `web`.
- Web backend: FastAPI under `src/pbi_agent/web/`, with routes in `src/pbi_agent/web/api/routes/`, orchestration in `src/pbi_agent/web/session_manager.py`, event/display publishing in `src/pbi_agent/web/display.py`, and Uvicorn startup helpers in `src/pbi_agent/web/server_runtime.py`.
- Frontend: Vite + React + TypeScript in `webapp/`, using `react-router-dom`, `@tanstack/react-query`, `zustand`, `@dnd-kit/core`, Tailwind CSS v4, and shadcn/ui. `bun run web:build` writes the SPA bundle to `src/pbi_agent/web/static/app`. That bundle is tracked in git: any `webapp/` source change must include it, rebuilt with `bun run web:build` under the CI-pinned Bun (1.4.4). CI fails on `git diff --exit-code` drift, and a Node-run Vite build changes chunk hashes.
- shadcn/ui config lives at `webapp/components.json`: style `radix-nova`, Tailwind CSS file `webapp/src/styles/index.css`, aliases `@/components`, `@/components/ui`, `@/lib`, `@/hooks`, and icon library `lucide` (`lucide-react`). Shared UI primitives live in `webapp/src/components/ui/`; `cn()` lives in `webapp/src/lib/utils.ts`.
- When changing web API contracts, keep `src/pbi_agent/web/api/routes/`, `src/pbi_agent/web/api/schemas/`, `src/pbi_agent/web/session_manager.py`, `webapp/src/api.ts`, and `webapp/src/types.ts` aligned.
- Docs site: VitePress in `docs/`; build separately with `bun run docs:build`.
- Display abstraction: `src/pbi_agent/display/protocol.py` defines `DisplayProtocol`; console output lives in `src/pbi_agent/display/console_display.py`; tests commonly use `tests/conftest.py::DisplaySpy`.
- Providers: `src/pbi_agent/providers/base.py` defines the abstract `Provider`; `src/pbi_agent/providers/__init__.py` exposes `create_provider()`. API shapes are OpenAI/xAI `Responses`, Google `Interactions`, Anthropic `Messages`, and generic OpenAI-compatible `Chat Completions`.
- Agent loop: `src/pbi_agent/agent/session.py` runs turns and tool follow-ups, `src/pbi_agent/agent/system_prompt.py` composes workspace instructions into the runtime prompt, and `src/pbi_agent/agent/tool_runtime.py` executes tool calls in parallel. Sub-agents are capped at 400 requests, 1800 seconds, and cannot recurse.
- Tools: `src/pbi_agent/tools/registry.py` registers all tools. Handlers receive `ToolContext` (`settings`, `display`, usage, tracer, parent context). Default built-ins: `shell`, `read_media`, `sub_agent`. Optional: `read_web_url`, `web_search`. Chat Interactive mode alone controls `ask_user`. `pbi-task` is handled inside `shell`, not installed on PATH.
- Settings: `src/pbi_agent/config.py` resolves runtime field-by-field from CLI flags, `PBI_AGENT_*` env vars, provider-specific env vars, saved providers/model profiles in `~/.pbi-agent/config.json`, then defaults, and loads `.env` via `python-dotenv`.
- Models and usage accounting: `src/pbi_agent/models/messages.py` defines `TokenUsage`, `ToolCall`, and `CompletedResponse`, and also loads model pricing/context windows (with optional user overrides from `~/.pbi-agent/model_catalog.json`).
- CLI `--doc`: every parser path has a packaged guide `src/pbi_agent/cli/guides/<dotted.path>.md` (root: `pbi-agent.md`), attached post-build by `src/pbi_agent/cli/doc.py`. Adding or renaming a command, subcommand or visible option requires updating its guide (and the parent's `## Subcommands` plus the root `## Commands` index); `tests/cli/test_doc.py` fails on missing guides, undocumented options, stale flags and usage drift.

## Testing Conventions

- Test files: `tests/test_*.py`, auto-discovered by pytest.
- Prefer pytest-style with plain `assert` and `@pytest.mark.parametrize`.
- `pyproject.toml` `addopts` already sets `-q --tb=short -x`; adding `-q` again yields `-qq` and hides the summary line. Read pass/fail from the exit code, or drop the extra `-q` to see totals.
- Known flaky: `tests/test_web_serve.py::test_lost_manager_lease_rejects_new_live_sessions` (fails about 1 in 7 on clean `master`). If it is the only failure, rerun it once in isolation and rerun the suite once; record both results. Do not treat it as a regression or loop on it. Fixing it is a tracked follow-up.
- Shared fixtures live in `tests/conftest.py`; `DisplaySpy` is the main display test double.
- Webapp tests use Vitest + jsdom + Testing Library and live alongside the frontend source under `webapp/src/**/*.test.ts` and `webapp/src/**/*.test.tsx`.
- Webapp test setup lives in `webapp/src/test/setup.ts`; shared frontend test helpers live under `webapp/src/test/`.
- Prefer testing user-visible behavior and state transitions over snapshots.
- For frontend networked code, mock at the `webapp/src/api.ts` boundary for unit/component tests instead of re-testing FastAPI responses in depth.
- For websocket flows, prefer mocked `WebSocket` instances with fake timers so reconnect behavior stays deterministic.
- Provider changes must update `test_<provider>_provider.py`; tool changes must update `test_<tool>.py`.
- Register new custom markers in `pyproject.toml` under `tool.pytest.ini_options.markers`.
- Import from `pbi_agent` directly — pytest adds `src/` to `sys.path`.

## Frontend UI Conventions

- Prefer shadcn/ui primitives from `webapp/src/components/ui/` before custom markup; add missing primitives with `bunx --bun shadcn@latest add <component> --cwd webapp` and read generated files before use.
- For shadcn docs/examples, use `bunx --bun shadcn@latest docs <component> --cwd webapp`; preview upstream changes with `--dry-run` / `--diff` and do not overwrite local component changes unless explicitly asked.
- Compose with shadcn patterns: full `Card` structure, `Alert` for callouts, `Empty` for empty states, `Separator` instead of ad-hoc borders, `Skeleton` for loading placeholders, `Badge` for labels, and `FieldGroup`/`Field` for forms.
- Styling should use semantic Tailwind/shadcn tokens (`bg-background`, `text-muted-foreground`, `border-border`, etc.) and `cn()` for conditionals; avoid raw color utilities, manual dark-mode color overrides, custom overlay z-indexes, and `space-x-*`/`space-y-*` utilities.
- Lint rule `shadcn/no-restyle` (`eslint.config.mjs`, `allow: ["layout"]`) rejects color, border, background and shadow utilities passed through `className` to `webapp/src/components/ui/*` primitives. Only layout classes are allowed at the call site. For a visual variant, add an opt-in `cva` variant in the primitive (default variant unchanged) and pin it with a primitive test.
- For icons, use `lucide-react`; icons inside `Button` should use `data-icon="inline-start"` or `data-icon="inline-end"` and avoid manual sizing classes when the component styles them.
- Dialog, Sheet, and Drawer content must include an accessible title; use a visually hidden title only when the visible design already provides equivalent context.
- For floating UI near viewport edges (tooltips, popovers, badges in topbars), do not assume Radix/shadcn `sideOffset` or `collisionPadding` creates visible page-edge margin. Radix Popper may not shift on the cross axis, so content can still touch/crop against the viewport. Verify edge placement manually; when a tooltip must keep a guaranteed gutter from every viewport edge, use positioning that clamps both axes (for example a fixed-position portal tooltip) or a primitive/configuration that explicitly supports cross-axis shifting.
- Settings modal forms should follow the existing `ProviderModal` pattern: `DialogContent.task-form-dialog`, `DialogHeader`, `task-form`, `task-form__body`, `FieldGroup`/`Field` controls, and `Separator` between form/list sections. Inside add dialogs, prefer flat list rows with safe gutters over nested `Card` wrappers or nested scroll containers; let the parent task-form body own scrolling unless an existing reference uses another pattern.

## Key Constraints

- Provider and tool HTTP communication must use `urllib.request`; do not add `requests` or alternate HTTP clients for those paths.
- Internal data files (indexes, caches, config, session DB) go in `~/.pbi-agent/`, never in the user's workspace.
- Respect workspace boundaries. `shell` starts at the workspace root but runs with host permissions; tool visibility is not a filesystem sandbox.
- Keep the web implementation aligned with the current FastAPI backend plus Vite/React frontend; do not introduce a parallel web framework or client stack.
- Validation by touched surface:
  - Python changes: `uv run ruff check .`, `uv run ruff format --check .`, `uv run basedpyright`, and the relevant `uv run pytest ...` scope.
    - `ruff format` also formats Python code fences in every Markdown file it checks (docs, skills, `.agents/**`), and CI runs `ruff format --check .`. After writing a `.md` with a Python fence, run `uv run ruff format <file>`; use a `text` fence for snippets not meant as formatted Python.
  - Frontend changes: `bun run test:web`, `bun run lint`, `bun run typecheck`, and `bun run web:build`.
  - Docs changes: `bun run docs:build`.
- Before handoff on broad changes, the repo-level checks are `uv run ruff check .`, `uv run ruff format --check .`, `uv run basedpyright`, `bun run lint`, `bun run typecheck`, and `uv run pytest`.
