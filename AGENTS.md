# AGENTS.md

**pbi-agent**: local CLI and browser coding agent. Default branch: `master`.

## Workflow

- Keep replies brief and compact. Lead with the outcome, avoid repetition, and expand only when requested.
- Stop after local changes. Commit, push, merge or open PRs only on explicit request. GitHub: `gh`, not `curl`.
- Use relative paths from workspace root and `python3`. Respect workspace boundaries: `shell` has host permissions, no sandbox.
- Explain approach before non-trivial edits. Report changed files, checks (including skips and failures), risks and next steps.

## Task tracking (`TODO.md`)

- Reset on session’s first task. Then append or update; retain earlier items.
- Before work, list ordered steps: action + independently verifiable outcome. Single item only for atomic tasks.
- Split by deliverable or behavior, not command or “Implement feature”. Separate investigation, implementation, tests and verification where applicable.
- Mark `- [>]` at start, `- [x]` immediately after verification, before next step. Never batch updates.
- Add new steps as `- [ ]` pending. Explain blocked `- [!]` or dropped `- [-]` steps. Reopen if checks uncover work.
- Before replying, reconcile checklist with results, including failed or skipped checks.

## Memory

- Check relevant `MEMORY.md` entries first. Recheck stale or unverified claims. Only main agent edits memory.
- Index: durable decisions, pitfalls and active follow-ups. Update in place when asked or useful. Tag `[verified YYYY-MM-DD]` or `[unverified]`.
- Read memory on demand. Link details in `.agents/memory/<topic>.md`.
- After each implementation, append one short change and validation note under `## Daily Log` → `### YYYY-MM-DD` at `MEMORY.md` end.
- First substantive task each day: distill previous log into index or topic pages. Replace old entries with today’s heading.
- Past sessions: `~/.pbi-agent/sessions.db` (`PBI_AGENT_SESSION_DB_PATH` overrides). Read-only: `sqlite3.connect("file:<path>?mode=ro", uri=True)`, bound parameters and `LIMIT`. `sessions.directory` stores lowercased workspace key, not necessarily a path.

## Implementation

- Under `src/pbi_agent/`: CLI `cli/entrypoint.py`, turns `agent/session/runtime.py`, built-ins `tools/registry.py`. MCP adds tools dynamically.
- CLI defaults to `web` with saved settings. Use `run` for provider/model flags. Command or visible option changes: update `cli/guides/` and affected indexes. Check `tests/cli/test_doc.py`.
- Provider and tool HTTP: `urllib.request` only. Default internal storage: `~/.pbi-agent/`, never workspace. Honor explicit overrides.
- Keep FastAPI (`src/pbi_agent/web/`) and Vite/React/TypeScript (`webapp/`). API changes: align routes, schemas, session manager and frontend client/types. Run `bun run web:api-types`. Include updated `webapp/src/api-types.generated.ts`.
- Reuse `webapp/src/components/ui/` primitives. Preserve customizations. Use semantic tokens and layout-only classes at call sites. Test opt-in `cva` variants; preserve defaults.
- Settings forms: follow `ProviderModal` (`FormDialog`, `FieldGroup`, `Field`). Give dialogs, sheets and drawers accessible titles. Check floating UI near viewport edges.

## Validation

- After each batch of edits, run `bun run quality:ci --base HEAD` in addition to the checks below. For broad changes, also run `bun run quality:ci` across the repository. Fix critical findings and analyzer errors, then rerun the gate before reporting completion. High and review findings are advisory.
- Python: `uv run ruff check .`, `uv run ruff format --check .`, `uv run basedpyright` and relevant pytest tests. Update tests for changed providers and tools.
- Protect credentials with fresh scratch `HOME` for every pytest run: `HOME="$(mktemp -d)" uv run pytest tests/cli/`. Omit path for full suite. Pytest stops at first failure.
- Frontend: `bun run test:web`, `bun run lint`, `bun run typecheck`, `bun run web:build`. Use Bun pinned in `package.json`. Include tracked bundle changes under `src/pbi_agent/web/static/app/`.
- Test user-visible behavior. Mock frontend requests at `webapp/src/api.ts`. Use mock WebSockets and fake timers for reconnects.
- Docs site: `bun run docs:build`. Markdown Python fences: `uv run ruff format <file>`.
- Broad changes: run all Python checks including full pytest, frontend lint and typecheck, plus affected surface checks.
