# MEMORY.md

Index of durable project memory, read on demand. Keep it short: goal, top rules, open follow-ups, links. Details live in `.agents/memory/*.md`. Conventions already in `AGENTS.md` or config are not repeated here.

Entry shape: rule/fact — why/evidence — `[verified YYYY-MM-DD]` or `[unverified]`. Untagged entries predate this convention (migrated 2026-11-07).

## Current Focus
- Project memory: index + topic pages, on-demand reading; memory rules and session-DB query guidance live only in `AGENTS.md`, never in the system prompt code (user decision). [verified 2026-12-19]
- Personal memory is separate: global SQLite, injected per main turn, session-scoped `memory` tool (add/update/delete). Profile controls injection and learning. No event table. [verified 2026-12-21]

## Top Rules
- Product features are for any project, team and host: never build in this repository's own workflow (user decision). [verified 2026-12-26]
- No migrations or backward-compat shims unless asked.
- Report skipped, hung, or broken checks instead of claiming green.
- `web:build` must run `bun --bun vite build`; Node-run Vite changes chunk hashes → CI static-asset drift. See `tooling.md`.
- Never rerun an old-SHA release; PyPI CDN lags, verify instead of republishing. See `tooling.md`.
- ChatGPT/Copilot: never replay `reasoning_text`+`reasoning_opaque` on tool-call messages (422). See `providers.md`.

## Open Follow-Ups
- Follow-ups: post-delivery interrupt removes the accepted live user item; accepted steers should stay. (`web.md`)
- ChatGPT continuation: live-unverified recovered-ID reuse, delayed/encrypted-reasoning recovery, proactive replay. (`providers.md`)
- `computer` tool: Linux driver not started; design, pitfalls and steps in `computer-linux.md`. macOS: elements scrolled out of an inner list of a WebKit page still count as visible. Direct Anthropic API untested (saved key rejected). (`computer.md`) [verified 2026-12-24]
- Packaging: transitive security minima are lock-only, not in published runtime metadata. (`tooling.md`)
- Unverified on real hosts: Windows self-update path; Linux GUI browser launch; NeMo-Speech.cpp STT on Windows x64/arm64 and Linux. (`tooling.md`)
- Background tasks: Windows `tty` (ConPTY) unsupported; single-turn end-of-turn wait has no time cap and wake turns are not persisted (open design calls). (`tools.md`)
- Web tests flaky under load: `SessionPage.test.tsx` "jumps to the linked line..." and one unhandled error, 2 of 6 full runs during gh-473, not reproduced after. [unverified]
- Composer: dark shell-mode border (`chart-4`, 2.57:1) is fainter than the raised idle border after gh-473. (`web.md`)
- Tests write to real `~/.pbi-agent/auth.json` (and a `sessions.db`): `tests/conftest.py` lacks `PBI_AGENT_AUTH_STORE_PATH` isolation. Until fixed run pytest with `HOME=<scratch>`. [verified 2026-11-28]

- Delete `_session_record` in `src/pbi_agent/storage/sessions.py` (use `SessionRecord(**dict(row))` again) once `feat/scheduled-tasks` is merged: only the shared local database needs it, real users never do (user decision). [verified 2026-12-26]
- Web i18n phase 4 (optional, deferred): replace English error matching with stable error codes; localize user-facing server messages and command descriptions. [verified 2026-12-27]

## Topic Pages
- `.agents/memory/tooling.md`: Ruff exceptions, tool pins, test hygiene, releases, upgrade, security.
- `.agents/memory/providers.md`: provider internals, Copilot, xAI, models/pricing, reasoning, OpenAI/ChatGPT, Google.
- `.agents/memory/tools.md`: shell, read_media, `browser_use`, background shell, `allowed_tools`, patching, MCP.
- `.agents/memory/runtime.md`: prompt assembly, catalogs, sub-agents, commands, replay, hooks, sandbox/init, branding.
- `.agents/memory/web.md`: API contracts, web sessions, channels, events, timeline, UI quirks, composer, follow-ups.
- `.agents/memory/computer.md`: `computer` tool decisions, macOS and Windows desktop pitfalls, provider image limits.
- `.agents/memory/computer-linux.md`: handoff for a Linux driver: what to plug in, lessons, cua's Linux findings (unverified), steps, open decisions.

- Prior implementation/validation notes: `.agents/memory/2026-12-02.md` (session `root_path`, `explore_workspace` comma-joined root error, v0.70.0 release), `.agents/memory/2026-12-01.md` (gh-473 composer border/`InputGroup` variant, gh-475 Background tasks panel + ticker-thread fix-forward, PR #478 test fix), `.agents/memory/2026-11-29.md` (gh-466 `explore_workspace` restore, factory intake merge + single release approval, gh-460 rejected, v0.68.0 release), `.agents/memory/2026-11-28.md` (Codex-inspired harness pass + live checks + review fixes, `strict: false` on Responses tools, ChatGPT-Codex developer-input system prompt, v0.67.0 release), `.agents/memory/2026-11-20.md` (workspace file links + line targets, web chat-interface prompt, prompt compression, multi-install dialogs, `/factory` pipeline + learn passes, #449 `--doc` guides, #450 table scroll, #455 tool-less requests, v0.66.0 release), `.agents/memory/2026-11-18.md` (Codex client version, GPT-6.2 pricing, Chat Completions content filtering, Windows upgrade assistant, v0.65.0 release), `.agents/memory/2026-11-13.md` (#149 trace timeline, composer skill tags/draft, headless-check recipe, Settings add-dialog scrolling, OpenAI/Claude pricing refresh + Claude ID dedup, trace token column, releases v0.57–v0.62), `.agents/memory/2026-11-12.md` (web terminal/ConPTY, local session titles, badge centering, session-title UI, #169 kits, releases v0.53–v0.56), `.agents/memory/2026-11-10.md` (includes #292 interrupt cleanup, #199 status dashboard, #344 questionnaire). [verified 2026-11-12]

- `.agents/memory/2026-12-18.md`: shell-first tools (only `pbi-task` intercepted), NeMo STT, Kits, workspace Git, releases v0.71–0.73. [verified 2026-12-18]
- `.agents/memory/2026-12-20.md`: interact charts/KPIs/tables/visual fences, timeline and composer UI, test-suite splits, SessionStore mixins, quality gate, HTTP/WebSocket streaming, Gemini 4 pricing, HyperFrames. [verified 2026-12-20]
- `.agents/memory/2026-12-21.md`: chart axis fitting, Node 25+ `localStorage` test fix, composer focus, personal memory tool and settings, tool failure classification, streaming fence handling. [verified 2026-12-21]
- `.agents/memory/2026-12-22.md`: inline visual shorthand and fields, static slash-command catalog, `init`/`kits add` starter files, sidebar New session button, context usage colors, quick replies, `browser_use`. [verified 2026-12-22]
- `.agents/memory/2026-12-25.md`: child conversations (#531), advisor, terminal Ctrl-C, chat file uploads, session screen and selection menu redesign, Mermaid reveal, sidebar and Settings redesign, `--hover` token, v0.80.0 release. [verified 2026-12-25]

## December 19 carry-forward [verified 2026-12-19]
- v0.74.0 published. Context windows explicit, auto-compaction at 80%. Prompts omit automatic memory; slash commands resolve in session workspace.
- Web: turn_activity drives dots. Workspace media previews, shared lightbox, lazy Mermaid, dashboard filters and shared single-use web form/question lifecycle verified. A2UI v1 prototype only, not a runtime dependency.

- Recent changes: provider history preserves tool images and exact request shape (`tools.md`, `providers.md`); Windows and macOS desktop control live checks and caveats in `computer.md`. [verified 2026-12-24]

- `.agents/memory/2026-12-26.md`: workspace panel, worktrees, Git/PR workflow, workspace picker, shared DB and scheduled task PR #546. [verified 2026-12-26]
- Scheduled tasks: global web management, workspace-local execution. CLI `schedules` actions take `--workspace PATH` or default to the shell workspace. Keep case-preserving roots in recent workspaces; directory keys are lowercased. [verified 2026-12-27]

## Daily Log

### 2026-12-27

- Global Scheduled page, owner discovery and CLI workspace override. Verified the switched agent shell creates a task only in the selected folder; checked long paths in mobile Chrome. 3,983 Python and 1,630 web tests passed (20 Python skips); checks and builds passed.
- Reproduced and fixed six scheduling review findings: temporary owners release idle leases, late discovery stops at shutdown, orphaned runs can be stopped without opening folders, and CLI workspace identity survives sandbox/worktree paths. 64 focused tests passed; five repeated lifecycle checks passed across five trials.
- Decoupled tool card expansion from live scroll resumption. All 59 timeline turn tests passed, including repeated bottom scrolls and Latest activity jumps.
- #548: persisted session pins, sorted before sidebar pagination without changing activity dates. Chrome verified pin, grouping switch and unpin. Python 3,991 passed (20 skipped), web 1,634 passed; static checks, quality gates and build passed.
- #548 revision: sized only the session actions dropdown to its longest label. Chrome at 320px and 1280px showed every Pin/Unpin, Edit title and Delete row at 37px with no overflow.
- #549: Settings floats above the visible inert workspace with a blurred backdrop. Chrome desktop/mobile, 1,634 web tests, lint, typecheck, build and changed-file quality gate passed.
- #550: Per-session browser and desktop decisions, explicit run/task opt-ins, disabled Kanban reruns override saved approval. Chrome verified separate prompts. Python 3,999 passed (20 skipped), web 1,634 passed; builds, static checks and quality gates passed.
- #550 revision: shadcn permission card with Deny/Approve and optional full Item text. Chrome desktop and 320px verified; 1,637 web and 643 focused Python tests, lint, types, build and both quality gates passed.
- Session controls no longer replay measurement fades; tool lists fold on streamed answers, tasks animate by ID, and branch distance has extra space. Chrome fixture verified both menus and task polling. 1,641 web tests passed, then 158 focused tests passed after motion refinements.
- Added a 4px gap between each branch sync arrow and count. All 9 BranchSwitcher tests, lint, types, build and changed-file gate passed.
- Corrected tool folding: wait for turn completion, not streamed text or finalizing (tool results). Regression reproduced; 1,641 web tests, lint, types, bundle and changed-file quality passed.
- v0.81.0 released via #551 (882a97d8), including folding fix 57a867a4. All six checks passed; verified tag, exact release body and successful PyPI upload in run 52041014334.
- Composer footer: compact StatusLine density and folding dividers; browser widths 360/600/896, 1,642 web tests, lint, types, build and quality passed.
- Moved panel shortcuts to top-right WorkspaceToggle with hover tab picker and last-view restore. Desktop/mobile browser checks, 1,641 web tests, lint, types, build and quality passed.
- Removed empty-chat helper sentence and added outlined welcome keycaps. 1,641 web tests, lint, types, build and changed-file quality passed.
- Explore folder scan: verified browser motion preference and frontend checks; superseded by simpler design below.
- Simplified Explore to one navigation pointer using the standard pixel transition. 1,641 web tests, lint, types, build and quality passed.
- Explore now opens one pixel folder on hover or focus. 1,642 web tests and build passed; after test lint fix, six focused tests, types, lint and quality passed.
- Welcome drafts share two-frame timing and static final art for reduced motion. 1,644 web tests, lint, types, build and changed-file quality passed.
- Composer queue hides background results, including manual-only ones. 1,646 web tests, lint, types, build and quality passed.
- Fixed eight UI issues across chat, sidebar, dashboard, tasks and tooltip timing. Chrome spot checks, 1,651 web tests, lint, types, build and changed-file quality passed.
- Chat hides the saved /compact reference when the streamed note matches. Verified once in Chrome against the original session and covered history-only fallback in timeline tests.
- Workspace turn events now drive chat-aware approval, input and completion alerts with cross-tab deduplication and gesture-primed sound. Python and 1,651 web tests, lint, types, build and both quality gates passed; Chrome smoke used mock banners and muted audio.
- Workspace toggle ignores first hover within 250 ms of closing. Chrome fixture confirmed close and re-entry; 1,652 web tests, lint, types, build and changed-file quality passed.
- Phase 1 i18n: System, English and French in Appearance with live browser detection and translated navigation. Chrome fixture confirmed persistence; 1,655 web tests, lint, types, build and changed-file quality passed.
- Advisor approved Phase 1 after accent-insensitive settings search and regression test. 1,656 web tests, lint, typecheck, build and changed-file quality passed.
- Phase 2 migrated frontend labels and locale formatting; advisor approved after live-switch fixes. Chrome fixtures, 1,664 web tests, 4,000 Python tests (20 skipped), lint/types, build and both quality gates passed.
- Phase 3 i18n: catalog tests and ESLint `i18n/no-ui-literals` guard new UI text; French labels, non-breaking punctuation and 320px headers fixed. Advisor approved; web tests, lint, types, build and both quality gates passed.
- v0.82.0 released via #552 (a8e54791): French UI, workspace toggle, alert fixes. 4,000 Python (20 skipped) and 1,688 web tests, live UI check and all six PR checks passed; verified tag, release body and successful PyPI upload in run 52065804624.
- Local helper model evaluation (no code change): stock LFM3-1.7B instruct Q4_K_M handled light prompt cleanup (15/15 after stripping leaked `</think>` text), but 0/14 commits were usable as is, next prompt matched the user at best 5/20 (thinking, 12 s median), and titles were worse than oot-oneliner. Raw `/completion` prompts need an explicit `<|startoftext|>`. [verified 2026-12-27]
- Same evaluation with LFM3-1.7B QAD Q4_0: draft cleanup 14/15 with no leaked thinking text, titles about 13/15 (first line only), commits 1/14, next prompt 4/20. Prefer QAD over Q4_K_M for the stock model; verdict unchanged. [verified 2026-12-27]
- Nanbeige4.3-3B Q4_K_M (Apache-2.0, 2.79 GB, thinking off, few-shot) is the best local helper model so far: commits 8/14, titles 13/15, draft cleanup 14/15, next prompt 4/20 exact; 5.7 GB resident with 16K context. Artificial Analysis free tier has no scores for small models. [verified 2026-12-27]
- Next prompt suggestion after each web chat turn (`web/session/next_prompts.py`, `ComposerSuggestion`), on by default, model in Settings > Prompt suggestions. A `TextRequest(background=True)` with all user and assistant messages, no tools; its cost stays out of the session total because the chat loop rewrites that total. On 73 past turns a dedicated small model matched the real next message as often as the cached session-shaped request (27% vs 29%, about 1 in 4) at 4 to 8 times lower cost, so the user chose it. New event types must also be added to `EVENT_TYPES` in `webapp/src/events.ts`, or the browser drops them. [verified 2026-12-27]
- Replaced Dashboard at `/dashboard` with seven Observability tabs, nearest-rank percentiles, opt-in call aggregates and trace drill-downs. Verified in desktop/mobile Chrome against payload-free local data; 1,700 web tests, 4,026 Python tests (20 skipped), static checks, build and quality gates passed. [verified 2026-12-27]
- Observability groups calls by event provider/model (run fallback) or tool with localized purposes, preserving legacy status links. Verified in Chrome, 11 targeted Python tests, 1,702 web tests, static checks, build and changed-file quality. [verified 2026-12-27]
- Added `/dashboard/runs/:runId` with scoped step links, recorded/inferred action labels and per-run repeat detection. Keep tool payloads lazy; the summary only derives bounded facts from inputs up to 65,536 characters. Desktop/mobile Chrome, 1,705 web tests, 4,027 Python tests (20 skipped), build and static gates passed. [verified 2026-12-27]
- Chat action “Analyze run” uses messages.turn_run_id from the producing turn, including live rekeys. Legacy links require a one-to-one completed run window in the same session. Verified distinct identical answers in Chrome, 1,706 web and 4,028 Python tests (20 skipped), build and quality gates. [verified 2026-12-27]
- Run Analysis → View in chat uses `?run=` and the chat scroller’s `scrollToMessage` after hydration (plain scrollIntoView loses to default anchoring). Verified desktop/mobile round trips to answer 8 of 25 identical replies, targeted web tests, build and quality. [verified 2026-12-27]
- TimelineEntry uses an icon-only magnifying glass shortcut with Analyze run tooltip. 1,708 web tests, lint, types, build and changed quality gate passed. [verified 2026-12-27]
- Run Analysis uses a 3:2 grid and constrained inspector. Model steps use captured cost or legacy token estimates without fetching payloads. Verified Chrome desktop/mobile, 4,028 Python and 1,708 web tests, build, static and quality gates. [verified 2026-12-27]
- Model performance retains tab=performance, charts API volume and model P95 only; Tools and Errors retain tool details. 1,709 web tests, lint, types, build and changed-file quality passed. [verified 2026-12-27]
- Models combines spend, API volume, P95 latency, run breakdown and call details. Legacy tab=performance resolves to Models with filters. 1,710 web tests, lint, types, build and changed-file quality passed. [verified 2026-12-27]
- RunsTable now matches the chat magnifying glass for Analyze run. 1,710 web tests, lint, typecheck, build and changed-file quality passed. [verified 2026-12-27]
- Run Analysis model and tool details start collapsed on each step and fetch only on expansion. 1,710 web tests, lint, types, build and changed-file quality passed. [verified 2026-12-27]
- Removed duplicate Run Analysis step and token footer; request diagnostics precede payloads, modal unchanged. 1,710 web tests, lint, types, build and changed-file quality passed. [verified 2026-12-27]
