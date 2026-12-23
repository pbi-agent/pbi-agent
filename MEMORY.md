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
- `test_tty_task_accepts_input_and_ctrl_c` times out on macOS, including alone on clean HEAD 0105bb4b. (`tests/test_background_tasks.py`) [verified 2026-12-22]
- Follow-ups: post-delivery interrupt removes the accepted live user item; accepted steers should stay. (`web.md`)
- ChatGPT continuation: live-unverified recovered-ID reuse, delayed/encrypted-reasoning recovery, proactive replay. (`providers.md`)
- `computer` tool: Windows driver never ran on Windows. The Windows CI job is its first real test. Direct Anthropic API untested (saved key rejected). (`computer.md`) [unverified]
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
- `.agents/memory/computer.md`: `computer` tool decisions, macOS and Windows desktop pitfalls, provider image limits.

- Prior implementation/validation notes: `.agents/memory/2026-12-02.md` (session `root_path`, `explore_workspace` comma-joined root error, v0.70.0 release), `.agents/memory/2026-12-01.md` (gh-473 composer border/`InputGroup` variant, gh-475 Background tasks panel + ticker-thread fix-forward, PR #478 test fix), `.agents/memory/2026-11-29.md` (gh-466 `explore_workspace` restore, factory intake merge + single release approval, gh-460 rejected, v0.68.0 release), `.agents/memory/2026-11-28.md` (Codex-inspired harness pass + live checks + review fixes, `strict: false` on Responses tools, ChatGPT-Codex developer-input system prompt, v0.67.0 release), `.agents/memory/2026-11-20.md` (workspace file links + line targets, web chat-interface prompt, prompt compression, multi-install dialogs, `/factory` pipeline + learn passes, #449 `--doc` guides, #450 table scroll, #455 tool-less requests, v0.66.0 release), `.agents/memory/2026-11-18.md` (Codex client version, GPT-6.2 pricing, Chat Completions content filtering, Windows upgrade assistant, v0.65.0 release), `.agents/memory/2026-11-13.md` (#149 trace timeline, composer skill tags/draft, headless-check recipe, Settings add-dialog scrolling, OpenAI/Claude pricing refresh + Claude ID dedup, trace token column, releases v0.57–v0.62), `.agents/memory/2026-11-12.md` (web terminal/ConPTY, local session titles, badge centering, session-title UI, #169 kits, releases v0.53–v0.56), `.agents/memory/2026-11-10.md` (includes #292 interrupt cleanup, #199 status dashboard, #344 questionnaire). [verified 2026-11-12]

- `.agents/memory/2026-12-18.md`: shell-first tools (only `pbi-task` intercepted), NeMo STT, Kits, workspace Git, releases v0.71–0.73. [verified 2026-12-18]
- `.agents/memory/2026-12-20.md`: interact charts/KPIs/tables/visual fences, timeline and composer UI, test-suite splits, SessionStore mixins, quality gate, HTTP/WebSocket streaming, Gemini 4 pricing, HyperFrames. [verified 2026-12-20]
- `.agents/memory/2026-12-21.md`: chart axis fitting, Node 25+ `localStorage` test fix, composer focus, personal memory tool and settings, tool failure classification, streaming fence handling. [verified 2026-12-21]

## December 19 carry-forward [verified 2026-12-19]
- v0.74.0 published. Context windows explicit, auto-compaction at 80%. Prompts omit automatic memory; slash commands resolve in session workspace.
- Web: turn_activity drives dots. Workspace media previews, shared lightbox, lazy Mermaid, dashboard filters and shared single-use web form/question lifecycle verified. A2UI v1 prototype only, not a runtime dependency.

## Daily Log

### 2026-12-22
- `interact` accepts inline visual shorthand (`value`, `headers`, numeric cells, optional IDs), normalized in `InteractionForm` and mirrored in `interactionShorthand.ts`. KPI `good_trend` up/down colors trends, neutral by default. Prompt says first suggestion is badged Recommended. Timeline shows "Waiting for your answer"; rendered visuals have no source link. Python suite passed except the known TTY timeout, web 1,149 passed, static checks, builds and both gates passed; checked in the live app. [verified 2026-12-22]
- Review fixes: `interact` status parses serialized arguments, as report rendering does. Numbers beyond 2^53-1 in cells or display values are rejected in Python and the browser; send exact values as strings. Python suite passed except the known TTY timeout, web tests, static checks, build and diff gate passed. `SessionPage.workspace.test.tsx` "keeps the workspace explorer closed" failed once under heavy parallel load, then passed 6 of 6 reruns. [verified 2026-12-22]
- Shortened prompt enhancement system text only. All 10 focused tests, Ruff, basedpyright and diff gate passed. [verified 2026-12-22]
- Project slash commands now prompt a file read and keep the latest path for follow-ups and resume, without persisting overrides. Session/prompt tests, Ruff, basedpyright, docs build and diff gate passed. [verified 2026-12-22]
- Simplified slash commands: static alias-to-path catalog with one read rule replaces active and previous command injections. No follow-up tracking. 189 session/prompt tests, Ruff, basedpyright, docs build and diff gate passed. [verified 2026-12-22]
- `pbi-agent init` and `/init` also create starter `TODO.md` and `MEMORY.md`. `TODO.md` starts empty and `MEMORY.md` has headings only, since `AGENTS.md` holds the instructions (user decision). `--force` replaces only `AGENTS.md`; existing TODO and memory files are always kept. Init, CLI, local-command and mention tests, Ruff, basedpyright, docs build and diff gate passed. [verified 2026-12-22]
- `kits add` (CLI and web) also creates missing `TODO.md` and `MEMORY.md` from the `init` templates. Kept simple: `AGENTS.md` comes only from the kit, and the two files are not listed as kit items (user decision). Power BI kit preload wording fix is in local clone `.tmp-kits/`, unpushed. Kit, init, CLI and web Python tests, static checks, docs build and diff gate passed. [verified 2026-12-22]
- Visual fields: added `steps` (public `items`, normalized to `steps`; no statuses means numbered), `descriptions` parallel to single/multi `options`, and clickable workspace paths in tables and notes (needs folder plus extension, or an explicit Markdown link). Web 1,181 tests, Python suite except the known TTY timeout, static checks, build and both gates passed; checked in the live app. `SessionPage.workspace.test.tsx` "jumps to the linked line" failed once under parallel load, then passed 6 reruns. [verified 2026-12-22]
- Collapsed sidebar rail shows an outlined "+" New session button above the nav, on every route (`AppSidebar.tsx`). The open sidebar keeps its own New button. `Ctrl+Shift+O` is handled only on session pages (`useSessionPreferences.ts`), so its hint does nothing on Kanban and Dashboard. Web 1,184 tests, lint, typecheck, build and diff gate passed; checked in the live app. [verified 2026-12-22]
- Context usage pill (`UsageBar.tsx`) is green, amber from 60% and red from 85% of the compaction threshold, neutral without data. Levels live in `contextLevel.ts`, shared with the status dialog ring; `Button` has an opt-in `tone` variant. Web 1,186 tests, lint, typecheck, build and diff gate passed; checked light and dark in the live app. A hidden browser pane freezes CSS transitions: finish animations before reading computed colors. [verified 2026-12-22]
- PR #515: moved initial tree fetch count to fake timers and checked the highlighted scroll target independently of tree scrolling. All 1,186 web tests, three focused reruns, lint, typecheck, build and diff gate passed. [verified 2026-12-22]
- Selecting assistant text shows one-click replies (Go ahead, No go, Explain) beside Reply (`QUICK_REPLIES` in `ReplySelectionPopover.tsx`). A click adds the reply card to the composer without sending. Web 1,189 tests, lint, typecheck, build and diff gate passed; checked in the live app at 1024px and 320px. [verified 2026-12-22]
- Quick replies have colored hovers: green Go ahead, red No go, blue Explain, through an opt-in `hoverTone` variant on `Button` (tinted background and icon, normal text color for contrast). Web 1,190 tests, lint, typecheck, build and diff gate passed; hovers checked in light and dark in the live app. [verified 2026-12-22]
- Added the `computer` tool: desktop control on macOS and Windows, off by default and switched on per model profile, with limits in Settings > Computer use and `pbi-agent config computer`. Also fixed tool images for Copilot, Vertex and OpenAI Responses, and image bytes in traces and compaction prompts. An independent review found 12 defects and the live run after it 4 more, all fixed with tests. Python 3,263 passed except the known TTY timeout, web 1,198 tests, static checks, builds, docs and both gates passed. Live on macOS with GPT-6.3-Astra, Claude Haiku 5.5 (Copilot) and Gemini 4 Neon; Windows only simulated. Details: `.agents/memory/computer.md`. [verified 2026-12-22]

### 2026-12-23
- `computer` review fixes for PR #518: a crashed helper is closed before the error is reported, because its output ends before the process does and the retry then waited out the full timeout (failed the Windows CI job). Single background keys that need Shift (`A`, `?`) go out as characters on Windows. Both new tests fail on the old source. `tests/computer` without the live tests, related tool and settings tests, Ruff, basedpyright and diff gate passed on Windows. [verified 2026-12-23]
- `computer` used for real on Windows 11 (three displays, 125% and 100% scaling): Edge, WPF, Windows Forms and Calculator, in the background and full screen, plus the Stop button and Esc from the web chat. Claude Haiku 5.5 (direct Anthropic API) and GPT-6.2 Sol (ChatGPT) each finished an eight-step form, checked by the page's own event log. Fixed: asking for a closed window by title no longer starts the app again; closing the last window no longer promises a next one; clearer errors for changed titles and elements out of view. Known: browser menus show their shadow as a black border in background screenshots. [verified 2026-12-23]
