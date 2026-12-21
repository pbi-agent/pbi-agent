# MEMORY.md

Index of durable project memory, read on demand. Keep it short: goal, top rules, open follow-ups, links. Details live in `.agents/memory/*.md`. Conventions already in `AGENTS.md` or config are not repeated here.

Entry shape: rule/fact — why/evidence — `[verified YYYY-MM-DD]` or `[unverified]`. Untagged entries predate this convention (migrated 2026-11-07).

## Current Focus
- Project memory: index + topic pages, on-demand reading; memory rules and session-DB query guidance live only in `AGENTS.md`, never in the system prompt code (user decision). [verified 2026-12-19]
- Personal memory is separate: global SQLite, injected per main turn, session-scoped `memory` tool (add/update/delete). Profile controls injection and learning. No event table. [verified 2026-12-21]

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
- Unverified on real hosts: Windows self-update path; Linux GUI browser launch; NeMo-Speech.cpp STT on Windows x64/arm64 and Linux. (`tooling.md`)
- Background tasks: Windows `tty` (ConPTY) unsupported; single-turn end-of-turn wait has no time cap and wake turns are not persisted (open design calls). (`tools.md`)
- Web tests flaky under load: `SessionPage.test.tsx` "jumps to the linked line..." and one unhandled error, 2 of 6 full runs during gh-473, not reproduced after. [unverified]
- Composer: dark shell-mode border (`chart-4`, 2.57:1) is fainter than the raised idle border after gh-473. (`web.md`)
- Tests write to real `~/.pbi-agent/auth.json` (and a `sessions.db`): `tests/conftest.py` lacks `PBI_AGENT_AUTH_STORE_PATH` isolation. Until fixed run pytest with `HOME=<scratch>`. [verified 2026-11-28]

## Topic Pages
- `.agents/memory/tooling.md`: Ruff exceptions, tool pins, test hygiene, releases, upgrade, security.
- `.agents/memory/providers.md`: provider internals, Copilot, xAI, models/pricing, reasoning, OpenAI/ChatGPT, Google.
- `.agents/memory/tools.md`: shell, read_media, background shell, `allowed_tools`, patching, MCP.
- `.agents/memory/runtime.md`: prompt assembly, catalogs, sub-agents, commands, replay, hooks, sandbox/init, branding.
- `.agents/memory/web.md`: API contracts, web sessions, channels, events, timeline, UI quirks, composer, follow-ups.

- Prior implementation/validation notes: `.agents/memory/2026-12-02.md` (session `root_path`, `explore_workspace` comma-joined root error, v0.70.0 release), `.agents/memory/2026-12-01.md` (gh-473 composer border/`InputGroup` variant, gh-475 Background tasks panel + ticker-thread fix-forward, PR #478 test fix), `.agents/memory/2026-11-29.md` (gh-466 `explore_workspace` restore, factory intake merge + single release approval, gh-460 rejected, v0.68.0 release), `.agents/memory/2026-11-28.md` (Codex-inspired harness pass + live checks + review fixes, `strict: false` on Responses tools, ChatGPT-Codex developer-input system prompt, v0.67.0 release), `.agents/memory/2026-11-20.md` (workspace file links + line targets, web chat-interface prompt, prompt compression, multi-install dialogs, `/factory` pipeline + learn passes, #449 `--doc` guides, #450 table scroll, #455 tool-less requests, v0.66.0 release), `.agents/memory/2026-11-18.md` (Codex client version, GPT-6.2 pricing, Chat Completions content filtering, Windows upgrade assistant, v0.65.0 release), `.agents/memory/2026-11-13.md` (#149 trace timeline, composer skill tags/draft, headless-check recipe, Settings add-dialog scrolling, OpenAI/Claude pricing refresh + Claude ID dedup, trace token column, releases v0.57–v0.62), `.agents/memory/2026-11-12.md` (web terminal/ConPTY, local session titles, badge centering, session-title UI, #169 kits, releases v0.53–v0.56), `.agents/memory/2026-11-10.md` (includes #292 interrupt cleanup, #199 status dashboard, #344 questionnaire). [verified 2026-11-12]

- `.agents/memory/2026-12-18.md`: shell-first tools (only `pbi-task` intercepted), NeMo STT, Kits, workspace Git, releases v0.71–0.73. [verified 2026-12-18]
- `.agents/memory/2026-12-20.md`: interact charts/KPIs/tables/visual fences, timeline and composer UI, test-suite splits, SessionStore mixins, quality gate, HTTP/WebSocket streaming, Gemini 4 pricing, HyperFrames. [verified 2026-12-20]

## December 19 carry-forward [verified 2026-12-19]
- v0.74.0 published. Context windows explicit, auto-compaction at 80%. Prompts omit automatic memory; slash commands resolve in session workspace.
- Web: turn_activity drives dots. Workspace media previews, shared lightbox, lazy Mermaid, dashboard filters and shared single-use web form/question lifecycle verified. A2UI v1 prototype only, not a runtime dependency.

## Daily Log

### 2026-12-21
- Line charts fit the y-axis to the data min–max (bars and flat series keep zero; zero rule only when in range) in `InteractionChart.tsx`. 15 chart tests, lint, typecheck, build and diff quality gate passed. Full web suite: 270 failures in 16 files (`localStorage` undefined, duplicate "Message" textbox) reproduce on unmodified HEAD source. [verified 2026-12-21]
- Bar charts also fit the axis: 10% of the range padded past the data (never crossing zero), bars grow from the nearest in-range bound. 15 chart tests, lint, typecheck, build and diff quality gate run; full web suite still shows the same baseline failures. [verified 2026-12-21]
- Web suite baseline fixed: Node 25+ defines a `localStorage` global that is undefined without `--localstorage-file` and shadows jsdom's; `webapp/src/test/setup.ts` now re-points it at `jsdom.window.localStorage`. 1120/1120 web tests, lint, typecheck and diff quality gate passed on Node 26.15.1. [verified 2026-12-21]
- ChatGPT backend omits reasoning.summary (Codex none); direct OpenAI keeps auto. 114 provider tests, Ruff, basedpyright and diff quality gate passed. [verified 2026-12-21]
- Composer restores focus after successful sends when editable, including queued follow-ups. Added Enter and click coverage; lint, typecheck, web build and diff quality gate passed. [verified 2026-12-21]
- Composer only restores lost or Send-button focus. Queued follow-up regression test reproduced search focus theft before the guard. [verified 2026-12-21]
- Open chat tools can use 85% of the chat area and output 60%. Verified compiled CSS heights in headless Chrome; web build and diff quality gate passed. [verified 2026-12-21]
- Global personal memory, Settings controls and 30s undo implemented. OpenAI compact schema 115 o200k tokens, disabled 0. Python 2,845 passed (11 skipped; TTY timeout passed on rerun), web 1,124 passed, static checks/build and both gates passed. [verified 2026-12-21]
- One Personal memory switch controls loading and learning together; off retains entries. Five memory integration tests, Ruff, basedpyright and both quality gates passed. [verified 2026-12-21]
- Profile memory: pinned rows show a pin beside Unpin; Delete matches destructive Settings actions. Three panel tests and changed-file gate passed. [verified 2026-12-21]
- Personal memory follows user profile before project rules in CLI and chat. Session tests, Ruff, types and diff gate passed. [verified 2026-12-21]
- Memory tool now returns plain text. Removed undo, expiry, API token and chat notices. Five integration tests, Ruff, types, lint and quality gates passed. [verified 2026-12-21]
- Composer uses native text for plain drafts; highlight spans inherit line height and match scrollbar width and trailing lines. Chrome layout checks passed at three widths. [verified 2026-12-21]
- Memory tool calls use the shared brain icon. Verified rendered SVG, web build and diff quality gate. [verified 2026-12-21]
- Plain handler error dictionaries now fail tool calls; timeline treats saved payload errors as failures even with stale success flags. Runtime and UI regressions, build and quality gates passed. [verified 2026-12-21]
- Responses replay rehydrates uploaded images from redacted traces and preserves assistant phase. Recorded turn compared offline; 404 tests, Ruff, types and diff gate passed. [verified 2026-12-21]
- Background task badges now align inline with title, duration and Stop. Chrome alignment at three widths (fallback font), 1128 web tests, lint, types, build and diff gate passed. [verified 2026-12-21]
- Streaming replies omit trailing Working, preserve citation links and defer code highlighting until fences close. 1,130 web tests, lint, typecheck, build and diff gate passed. [verified 2026-12-21]
- Streaming fence detection uses parsed code lines to reject indented false closers. 1,134 web tests, lint, types, build and diff gate passed. [verified 2026-12-21]
