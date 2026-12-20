# MEMORY.md

Index of durable project memory, read on demand. Keep it short: goal, top rules, open follow-ups, links. Details live in `.agents/memory/*.md`. Conventions already in `AGENTS.md` or config are not repeated here.

Entry shape: rule/fact — why/evidence — `[verified YYYY-MM-DD]` or `[unverified]`. Untagged entries predate this convention (migrated 2026-11-07).

## Current Focus
- Memory design: index + topic pages, on-demand reading; memory rules and session-DB query guidance live only in `AGENTS.md`, never in the system prompt code (user decision). [verified 2026-12-19]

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

## December 19 carry-forward [verified 2026-12-19]
- v0.74.0 published. Context windows explicit, auto-compaction at 80%. Prompts omit automatic memory; slash commands resolve in session workspace.
- Web: turn_activity drives dots. Workspace media previews, shared lightbox, lazy Mermaid, dashboard filters and shared single-use web form/question lifecycle verified. A2UI v1 prototype only, not a runtime dependency.

## Daily Log

### 2026-12-20
- Unified web input and display in `interact`; display returns an immediate result. Mock session replay tested success and failure across turns; Python 2,642 passed/11 skipped, web 1,014 passed, static checks and both builds passed. [verified 2026-12-20]
- Added concise reply and display guidance; interleaved shell/card timeline cases passed (100 frontend tests, 2 provider replay tests, static checks). [verified 2026-12-20]
- Added interact selection rules to the model-facing description; 41 interaction tests and Python static checks passed. [verified 2026-12-20]
- Selectable input tables use unique first-column IDs and preserve hidden selections on filtering. Python 2,647 passed/11 skipped; live event regression, static checks and production bundle references passed. [verified 2026-12-20]
- Added interact comparison cards; recommendation is independent of the selected ID. Python 2,655 passed/11 skipped, static checks passed, Chrome verified 375/1050px layouts and selection. [verified 2026-12-20]
- Added read-only bar/line/donut fields and KPI cards with optional signed percentage trend. Python 2,678 passed/11 skipped; Chrome 375/1050px verified labels, local data views, optional badges and no overflow. [verified 2026-12-20]
- Fixed interact SVG scaling, compact values, KPI trend badges and optional donut selection. Chart tests, lint, typecheck, build and Chromium checks at 375/1124px passed. [verified 2026-12-20]
- Moved donut values beside legend labels; 10 chart tests, lint, typecheck and web build passed. [verified 2026-12-20]
- Added shared interact sections, columns, tabs and accordion. Chrome verified 375/1050px responsive tracks and invalid-tab recovery; 3 focused layout tests passed. [verified 2026-12-20]
- Fixed default tab underline overflow and contained thumbnail scrolling. Chrome verified 375/1200px session widths, tabs and isolated mobile gallery scrolling. [verified 2026-12-20]
- Web read_media previews now retain exact image bytes via upload IDs in timeline snapshots. Deleted-source session API replay passed; Python 2,693 passed/11 skipped, web 1,036 passed, static checks and bundle build passed. [verified 2026-12-20]
- Compacted `/review`: optional task context, flexible output, caller verdicts retained. Checked factory requirements and `git diff --check`. [verified 2026-12-20]
- Updated `/fix-review` to accept free-form and structured findings. Checked against `/review`; `git diff --check` passed. [verified 2026-12-20]
- Interactive mode now uses a dashboard toggle and `interact.prompt_usage` for visual reports. Verified on/off prompts, 321 focused Python tests, 1,036 web tests, static checks and bundle build. [verified 2026-12-20]
- Simplified interactive mode tooltip to explain tailored forms and visuals. Toggle test and web build passed. [verified 2026-12-20]
- Added responsive bar/line categories and bar values. Chromium resize checks, 1,038 web tests, final chart tests, lint, typecheck and build passed. [verified 2026-12-20]
- Run Detail uses CodeBlock for highlighted, indented JSON including serialized objects and arrays; original copy behavior preserved. 1,038 web tests, lint, typecheck and build passed. [verified 2026-12-20]
- Run Detail JSON now uses RunJson with high-contrast tokens, line numbers and indentation guides. Verified dark rendering and long-line wrapping in Chrome. [verified 2026-12-20]
- Moved Run Detail copy buttons to section headers. Confirmed rebuilt payload panels omit the reserved right column. [verified 2026-12-20]
- Added focus-ring clearance and prevented horizontal scrolling in FormDialog and agent, command and skill catalog dialogs. Chrome checked shared form at 375/820px; 1,038 web tests, lint, typecheck and build passed. [verified 2026-12-20]
- Replaced top-bar context gauge with percentage + HoverCard using the session compaction threshold; retained run history. Frontend tests (1,036), lint, typecheck and build passed. [verified 2026-12-20]
- Styled context as a pill with compact input/output/reasoning counts and exact hover values. All 1,036 web tests, lint, typecheck and build passed. [verified 2026-12-20]
- Replaced TODO view with collapsible Trace-based Plan, retaining live Markdown and filters. All 1,037 web tests, lint, typecheck and build passed. [verified 2026-12-20]
- Aligned local Bun, package.json and CI on 1.5.0. Workflow tests and frozen install passed; web and docs builds passed without tracked asset drift. [verified 2026-12-20]
- Composer now uses stacked Input Group addons and shared attachment cards; model profiler unchanged. 1,040 web tests, lint, typecheck, build and isolated Chrome layout checks passed. [verified 2026-12-20]
- Composer uses color-only slash/shell, file, agent and skill highlighting. 1,043 web tests, lint, typecheck, build passed; Chrome text-width delta ≤0.032px at 320/1100px. [verified 2026-12-20]
- Composer plus opens the native image picker directly. 1,043 web tests, lint, typecheck and build passed. [verified 2026-12-20]
- Todo now uses a Trace-based Task per file, auto-closing completed work. 1,044 web tests, lint, typecheck and build passed. [verified 2026-12-20]
- Todo lists now start expanded even when completed and preserve manual collapse on refresh. 1,045 web tests, lint, typecheck and build passed. [verified 2026-12-20]
- SessionTimeline uses @shadcn/react MessageScroller for text-turn anchoring and live following. Chrome checked anchoring, pause and unread return; 1,046 web tests, lint, typecheck and build passed. [verified 2026-12-20]
- Added timeline header message jumps and last-question opening. Chrome verified 375/500px menus and jump positions; 1,048 web tests, lint, typecheck and build passed. [verified 2026-12-20]
- Moved jump menu from header to transcript edge. Chrome checked hover, focus, open menu and 375px layout; 1,048 web tests, lint, typecheck and build passed. [verified 2026-12-20]
- Only newest prompt anchors; group following Working activity in the same row to avoid index drift. Chrome: three follow-ups at 52px; 1,051 web tests, lint, typecheck and build passed. [verified 2026-12-20]
- Inset transcript navigation 20px; Chrome layout fixture at 375/900px showed 5px clearance beside a 15px scrollbar. Build passed. [verified 2026-12-20]
- Shared composer/sent token colors, added draft suggestions and turn replies, and unified execution rows on Trace. Chrome fixture checked 375/990px; 1,055 web tests, lint, typecheck and build passed. [verified 2026-12-20]
- Command headers omit default cwd and keep parameters, status and Stop inline. Chrome verified 250/375/1100px, 1,056 web tests, lint, typecheck and build passed. [verified 2026-12-20]
- Added terminal diagnostics, workspace change review, patch-only turn files and source previews for matching links. Chrome 320/960px, Python 2,694 passed/11 skipped, web 1,065 passed, static checks and build passed. [verified 2026-12-20]

- Matched session right panels to the app sidebar transition; frontend suite, reopen regression, lint, typecheck and bundle build passed. [verified 2026-12-20]
- Release prompt spacer once per live turn; position Trace to contain absolute status labels. Chrome 375/1205px: 24px bottom gutter through 12 tools, manual scroll held. 1,067 web tests, lint, types and build passed. [verified 2026-12-20]
- Coordinated Working and transcript follow pauses; bounded five rows, reserved changes strip, added Latest activity. Chrome 375/990px stream fixtures, 1,069 web tests, lint, types and build passed. [verified 2026-12-20]
- Added adaptive interact tables, changes with status/impact, paired preview frames and guidance. Chrome 375/940px fixtures, Python 2,705 passed/11 skipped, web 1,073 passed, static checks and bundle passed. [verified 2026-12-20]
- Reduced interact definition + guidance from 923 to 594 o200k_base tokens; split changes/preview help. Validated all five examples and runtime limits; Python suite and static checks passed. [verified 2026-12-20]
- Added sessions list/show/search with JSON and optional recorded tools; CLI and session store tests 673 passed, 2 skipped. Ruff and basedpyright passed. [verified 2026-12-20]
- Fixed search ordering after forks; regression reproduced then passed. CLI/store tests 674 passed, 2 skipped; Ruff and basedpyright passed. [verified 2026-12-20]
- Added assistant-only visual Markdown fences with shared read-only layouts, bounded validation and streaming fallback. Full Python suite, static checks, 1,094 web tests and bundle build passed. [verified 2026-12-20]
- Web chat teaches visuals independently (+71 o200k_base tokens with interact, +134 without); shared examples, inline aliases and offline scoring. Python 2,735 passed/11 skipped, web 1,106 passed, static checks, bundle and wheel passed. [verified 2026-12-20]
- Web chat now injects visual instructions only with interact active; prompt/session tests and Python static checks passed. [verified 2026-12-20]
- Added two-series line and grouped bar comparisons via options and three-cell rows in interact and inline visuals. Python 2,737 passed/11 skipped; web 1,110 passed plus six additional rejection cases, static checks and bundle passed. [verified 2026-12-20]
- Split tests/test_web_serve.py into 31 tests/web/ feature modules with shared helpers. All 252 cases passed; definition parity, Ruff and basedpyright passed. [verified 2026-12-20]
- Split tests/test_session.py into 20 tests/session/ modules. All 121 cases passed; definition parity, Ruff, basedpyright and docs build passed. [verified 2026-12-20]
- Split tests/test_openai_provider.py into 22 tests/openai_provider/ modules. All 111 cases passed in both orders; definition parity, Ruff and basedpyright passed. [verified 2026-12-20]
- Split seven remaining Python suites into 62 feature modules. All 463 cases passed in both orders; definition parity, Ruff and basedpyright passed. [verified 2026-12-20]
- Split SessionStore into storage/ mixins sharing one Database lock and connection; session_store.py remains the facade. Schema/API parity, concurrent round trip, wheel, static checks and Python suite (2,738 passed, 11 skipped) verified. [verified 2026-12-20]
- Extracted timeline, session page and composer logic into 20 modules. Verified 1,117 web and 2,738 Python tests (11 skipped), static checks, bundle references and Chrome at 375/1100px. [verified 2026-12-20]
- Deferred terminal and explorer panels; session chunk 278 kB. Fixed React test updates and synchronized the pending-question snapshot with event_lock. Build, static checks, 1,118 web and 2,738 Python tests passed (11 skipped); removed clean .worktrees checkout. [verified 2026-12-20]
- Added non-blocking bun run quality reports (full, changed, diff, JSON and CI); 22 focused tests passed, 762 files scanned in 1.33s, historical Markdown/JSON parity verified. [verified 2026-12-20]
- Refactored Python runtime, providers, CLI, web, React state/UI and split three Vitest suites. Unchanged quality rules: 71 → 0 critical, 0 classified regressions; 2,760 Python passed/11 skipped, 1,118 web passed, static checks and builds passed. [verified 2026-12-20]
- quality:ci now fails the test job on current critical findings or analyzer errors. Verified 27 tests, static checks, full clean scan and temporary failing diff. [verified 2026-12-20]
- Added post-edit quality gate instructions to AGENTS.md; local gate and whitespace checks passed. [verified 2026-12-20]
- Streamed ChatGPT WebSocket text to live-only web previews and TTY, preserving final output on retries. Mocked frames and live-event replay isolation verified; 2,767 Python passed/11 skipped, 1,119 web passed, static checks, quality gates and web build passed. [verified 2026-12-20]
- ChatGPT subscription requests default to low text verbosity. Provider tests, Ruff, basedpyright and diff quality gate passed. [verified 2026-12-20]
- Enabled incremental SSE previews across all HTTP providers, retaining ChatGPT WebSocket. Loopback and fixtures passed; 2,813 Python passed/11 skipped plus two Vertex error cases, 1,119 web passed, static checks, quality gates and web build passed. [verified 2026-12-20]
- Added Gemini 4 (carbon/neon/helium/hydrogen), 3.8/3.6 Flash, 3.5/3.1/2.5 Flash-Lite pricing and 1M context windows to model_catalog.json. 175 focused pytest tests, Ruff, basedpyright and diff quality gate passed. [verified 2026-12-20]
- Closed the ChatGPT WebSocket when a response stream is abandoned before its terminal event (review finding on b63ecc85). New regression test, provider tests, Ruff, basedpyright and diff quality gate run. [verified 2026-12-20]
- Kept live-only streaming previews out of Kanban task summaries and trimmed the TTY preview to the newest lines that fit the terminal (review findings on b63ecc85). New regression tests, web task tests, Ruff, basedpyright and diff quality gate run. [verified 2026-12-20]
- Applied review fixes to HTTP streaming (be80bbe4): `streaming.stream_error` retries transient streamed errors and raises `StreamError` for permanent ones; index-less chat tool calls stay separate; `reasoning_details` fragments merge by index/type; incomplete xAI/Vertex Responses with output are returned. Fixtures only, not live accounts. New regression tests, full pytest, Ruff, basedpyright and diff quality gate passed. [verified 2026-12-20]
- Installed hyperframes from isolated upstream skills/hyperframes via pbi-agent (repo archive contains unrelated symlink); verified enabled and identical files. [verified 2026-12-20]
- Node 26, HyperFrames 0.10.57 and Chrome shell installed; videos/trends v0.74.0 sample passed check, render and visual review (300 frames, 1080p). [verified 2026-12-20]
- Removed HyperFrames reporting, attribution and account checks plus VitePress analytics example; workspace skills scan clean. [verified 2026-12-20]
