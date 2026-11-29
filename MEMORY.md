# MEMORY.md

Index of durable project memory, preloaded into every main-agent session (first 200 lines / 25 KB only). Keep it short: goal, top rules, open follow-ups, links. Details live in `.agents/memory/*.md`. Conventions already in `AGENTS.md` or config are not repeated here.

Entry shape: rule/fact — why/evidence — `[verified YYYY-MM-DD]` or `[unverified]`. Untagged entries predate this convention (migrated 2026-11-07).

## Current Focus
- Memory redesign (2026-11-07): index + topic pages, capped injection; memory rules and session-DB query guidance live only in `AGENTS.md`, never in the system prompt code (user decision). [verified 2026-11-07]

## Top Rules
- No migrations or backward-compat shims unless asked.
- Report skipped, hung, or broken checks instead of claiming green.
- `web:build` must run `bun --bun vite build`; Node-run Vite changes chunk hashes → CI static-asset drift. See `tooling.md`.
- Never rerun an old-SHA release; PyPI CDN lags, verify instead of republishing. See `tooling.md`.
- ChatGPT/Copilot: never replay `reasoning_text`+`reasoning_opaque` on tool-call messages (422). See `providers.md`.

## Open Follow-Ups
- Follow-ups: post-delivery interrupt removes the accepted live user item; accepted steers should stay. (`web.md`)
- ChatGPT continuation: live-unverified recovered-ID reuse, delayed/encrypted-reasoning recovery, proactive replay. (`providers.md`)
- Packaging: transitive security minima are lock-only, not in published runtime metadata. (`tooling.md`)
- Unverified on real hosts: Windows self-update path; Linux GUI browser launch. (`tooling.md`)
- Background tasks: Windows `tty` (ConPTY) unsupported; 46 catalog entries lack `context_window` (user adds them); single-turn end-of-turn wait has no time cap and wake turns are not persisted (open design calls). (`tools.md`)
- Tests write to real `~/.pbi-agent/auth.json` (and a `sessions.db`): `tests/conftest.py` lacks `PBI_AGENT_AUTH_STORE_PATH` isolation. Until fixed run pytest with `HOME=<scratch>`. [verified 2026-11-28]

## Topic Pages
- `.agents/memory/tooling.md`: Ruff exceptions, tool pins, test hygiene, releases, upgrade, security.
- `.agents/memory/providers.md`: provider internals, Copilot, xAI, models/pricing, reasoning, OpenAI/ChatGPT, Google.
- `.agents/memory/tools.md`: explore_workspace, shell, background shell, `allowed_tools`, patching, MCP.
- `.agents/memory/runtime.md`: prompt assembly, catalogs, sub-agents, commands, replay, hooks, sandbox/init, branding.
- `.agents/memory/web.md`: API contracts, web sessions, channels, events, timeline, UI quirks, composer, follow-ups.

- Prior implementation/validation notes: `.agents/memory/2026-11-28.md` (Codex-inspired harness pass + live checks + review fixes, `strict: false` on Responses tools, ChatGPT-Codex developer-input system prompt, v0.67.0 release), `.agents/memory/2026-11-20.md` (workspace file links + line targets, web chat-interface prompt, prompt compression, multi-install dialogs, `/factory` pipeline + learn passes, #449 `--doc` guides, #450 table scroll, #455 tool-less requests, v0.66.0 release), `.agents/memory/2026-11-18.md` (Codex client version, GPT-6.2 pricing, Chat Completions content filtering, Windows upgrade assistant, v0.65.0 release), `.agents/memory/2026-11-13.md` (#149 trace timeline, composer skill tags/draft, headless-check recipe, Settings add-dialog scrolling, OpenAI/Claude pricing refresh + Claude ID dedup, trace token column, releases v0.57–v0.62), `.agents/memory/2026-11-12.md` (web terminal/ConPTY, local session titles, badge centering, session-title UI, #169 kits, releases v0.53–v0.56), `.agents/memory/2026-11-10.md` (includes #292 interrupt cleanup, #199 status dashboard, #344 questionnaire). [verified 2026-11-12]

## Daily Log

### 2026-11-29
- gh-466 shipped via `/factory` (PR #467, merge `61346f94`): `explore_workspace` restored, `read_image` removed, group `read-image` → `read` (breaking, no aliases), skills load via `explore_workspace`, gallery keyed on it, bundle rebuilt with `bunx bun@1.4.4 run web:build`. 2714 pytest, 899 web tests, ruff, format, basedpyright, lint, typecheck, docs build passed; live Copilot claude-haiku-5.5 CLI turn made the five calls incl. image; web gallery live-checked with a mock model only. Factory rule added: planner on Fable, other stage agents on Opus. Details: `tools.md`. [verified 2026-11-28]
- Factory: merged `triage` into `intake` (pipeline now 7 stages). Conductor writes `task.md`, `investigator` writes `intake.md` (`intake: proceed|needs-human|reject`), one profile gate `intake` (docs `auto` + `investigate: false`; bug_fix `auto`; build `approve`). Old task folders keep `triage.md`; old ledger `triage` rows don't count toward `intake` promotion. Format check passed. [verified 2026-11-29]
- Factory: one human approval per task, at release (after reviewers clean + verify pass). All other gates auto/skip; high risk only forces release `approve` (docs too). needs-human/reject/limit stops are blocking questions, not gates. Dropped the "hold release" option. [verified 2026-11-29]
- gh-460 (`add shadcn lint`) rejected at intake: `@shadcn/lint` already set up by `8728550d` (eslint.config.mjs + CI `bun run lint`). Issue commented and closed; learn skipped at the user's request. Possible cleanup (not done): stale "warn" block in `eslint.config.mjs`, leftover `webapp/package.json`/`webapp/bun.lock`. [verified 2026-11-29]
- v0.68.0 released (PR #469, merge `3b90c90c`): #467 + #468; the release commit also included the gh-460 task records at the user's request. Release run 46207945402: PyPI + GitHub Release succeeded, body starts `# v0.68.0`. [verified 2026-11-29]
