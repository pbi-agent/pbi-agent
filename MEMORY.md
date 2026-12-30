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
- ChatGPT: HTTPS/SSE only, full active-turn replay without response IDs. (`providers.md`) [verified 2026-12-30]
- `computer` tool: Linux driver not started; design, pitfalls and steps in `computer-linux.md`. macOS: elements scrolled out of an inner list of a WebKit page still count as visible. Direct Anthropic API untested (saved key rejected). (`computer.md`) [verified 2026-12-24]
- Packaging: transitive security minima are lock-only, not in published runtime metadata. (`tooling.md`)
- Unverified on real hosts: Windows self-update path; Linux GUI browser launch; NeMo-Speech.cpp STT on Windows x64/arm64 and Linux. (`tooling.md`)
- Background tasks: Windows `tty` (ConPTY) unsupported; single-turn end-of-turn wait has no time cap and wake turns are not persisted (open design calls). (`tools.md`)
- `tests/web/test_todo.py` "resuming session keeps tool history" fails about half the time under load, also on v0.89.0: the session worker resets the list while the test fills it. [verified 2026-12-30]
- Web tests flaky under load: `SessionPage.test.tsx` "jumps to the linked line..." and one unhandled error, 2 of 6 full runs during gh-473, not reproduced after. [unverified]
- Composer: dark shell-mode border (`chart-4`, 2.57:1) is fainter than the raised idle border after gh-473. (`web.md`)
- Tests write to real `~/.pbi-agent/auth.json` (and a `sessions.db`): `tests/conftest.py` lacks `PBI_AGENT_AUTH_STORE_PATH` isolation. Until fixed run pytest with `HOME=<scratch>`. [verified 2026-11-28]

- Delete `_session_record` in `src/pbi_agent/storage/sessions.py` (use `SessionRecord(**dict(row))` again) once `feat/scheduled-tasks` is merged: only the shared local database needs it, real users never do (user decision). [verified 2026-12-26]
- File index: outside Git, a file created mid-session stays unknown to the web UI until the index is refreshed; `git status` hides this in repositories. Affects Files only; Todo no longer watches workspace files. [verified 2026-12-28]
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
- `.agents/memory/2026-12-27.md`: scheduled task fixes, pins, local helper evaluations, next prompts, Observability and Run Analysis. [verified 2026-12-28]
- `.agents/memory/2026-12-28.md`: composer, settings, profile CLI, title generation and native Todo. Todo uses normal tool history, hooks and traces. Only the live list resets on resume (user decision). [verified 2026-12-29]
- `.agents/memory/2026-12-29.md`: native Todo guidance, progression and review fixes, Interactive mode in Preferences, v0.84.0 preparation. [verified 2026-12-29]

## Daily Log

### 2026-12-30

- Sub-agent guidance (`prompt_usage`, `task` schema) asks for high-level briefs: goal, key context, references, no steps. Focused prompt/tool tests, Ruff, basedpyright and changed-file gate passed; model behavior not evaluated live.
- Changes tab: Create PR after push, persistent View PR, and wait for running or failed CI before Merge. 1,740 web tests, focused polling test, lint, types, build and changed-file gate passed.
- Merge confirmation: opt-in gh --delete-branch with local branch, head, clean tree and worktree guards. 89 Git integration tests (stand-in gh), 1,741 web tests, Ruff, types, lint, build and quality gate passed.

- Terminal Run: use xterm paste for multiline snippets after mode negotiation, then Enter. Focused tests and live Chrome → macOS zsh SHA-256 checks passed for 1,558 and 16,384 bytes plus a follow-up command.

- Chat: adaptive answer pacing drains Mermaid backlogs across commit. Chrome fixture confirmed progressive catch-up after reveal; 1,747 web tests, lint, types, build and changed-file gate passed.

- ChatGPT: removed provider WebSocket transport; HTTPS/SSE replays active turns without response IDs. Local TLS tool follow-up, 297 provider/history tests, Ruff and basedpyright passed; live account not tested.
- ChatGPT HTTPS: 300s opening and per-SSE-event deadlines; independent HTTP/stream counters share max_retries (default 3), jittered backoff and Retry-After. Local TLS, 1,153 tests (2 skipped), Ruff, basedpyright and changed-file gate passed; no live account test.
- ChatGPT recovery: fixed read-error retries, SSE failure classification, stalled HTTP error cleanup and interruptible retry waits. Advisor re-review agreed; 1,173 targeted tests passed (2 skipped), including loopback stalls; Ruff, basedpyright and changed-file gate passed.
- Changes comments: keep composer focus after adding a code quote. Two-Enter regression reproduced before fix; 16 reply tests passed including immediate typing in Changes and main chat.
- Clear quote selection before focusing composer. Live Chrome accepted immediate typing after Enter and quick actions in chat and Changes. 1,748 web tests, build, lint, types and changed-file gate passed.
- Composer: track pending replies for single Escape and Ctrl/Cmd+Z. Live Chrome verified chat and Changes removal plus immediate typing; 1,750 web tests, lint, types, build and changed-file gate passed.
- Advisor re-review agreed: composer-local reply IDs work without randomUUID; saved edits reset undo. Live Chrome confirmed edit protection, Escape and fresh reply undo. Reply and panel fallback tests plus quality gate passed.
- Model requests: all providers use `providers/model_stream.py`. Idle deadline counts sleep and ignores keepalives (ChatGPT 45s open/120s idle, others 300s, was up to 1h); Stop works mid-request; sleep reopens the request outside the retry budget (Windows uses unbiased interrupt time to detect it). `keep_awake.py` blocks idle sleep during runs (Settings > Preferences, on by default). Live macOS run, stop and switch passed with a fake model; Python and 1,753 web tests, Ruff, types, lint, build and quality gate passed except the flaky todo test. Windows/Linux lock and real accounts not tested.
- CopyShortcut releases pointer focus so tab return cannot reopen Copy. Assistant turn regression failed before and passed after; keyboard activation retains focus.
- Run analysis: replaced highlights with a full-width RunInputChart. Build passed; verified 1,536px chart width and click-to-inspect on the live run.
- Session composer: workspace above prompt, attachment/profile and context donut below. Verified desktop, 360px usage popover and 320px multiline input/profile menu in Chrome. Types, lint, build and changed-file gate passed.
- Composer header: balanced spacing around the focused input ring. Chrome measured 6px above and below controls at desktop and 360px widths; build, lint, types and changed-file gate passed.
- Removed elapsed-time and provider request caps for foreground/background sub-agents; 167 tests passed including 401 requests over 2,005 simulated seconds and manual cancellation.
- Dedicated running sub-agents accept checkpoint and after-finish follow-ups by call ID; drafts and queues stay isolated. Chrome mock, provider/API regressions, 1,755 web tests, build, types, lint and quality gates passed.
- Running sub-agents share the main composer footer; back navigation moved to the heading. Verified matching donut alignment in Chrome and 1,755 web tests passed.
- Sub-agent workspace is now a read-only folder label. Chrome at 360px confirmed only the main session shows a picker and both footer rows center at y=678; 61 focused tests and build passed.
- Main session steers running children by task_id at checkpoints, sharing the web queue; session_id continues completed children. 147 focused tests, Ruff, types and docs passed.
- Composer context button: tooltip breaks the context down (`ContextTooltip`, `GET /api/sessions/{id}/context`, `web/session/context_breakdown.py`). Fixed parts are estimated at 4 chars per token from the saved prompt and the last main-agent request's tools; messages are the rest of the reported total. Hidden while the menu is open and not reopened by its focus return. Browser check (dark, light, 360px), 1,759 web tests, Python tests, Ruff, types, lint, build and changed-file gate passed; `test_todo.py::test_resuming_session_keeps_tool_history_not_live_steps` is flaky under load.
- OpenAI, ChatGPT and Azure Responses profiles now support reasoning_summary (auto by default, concise, detailed, none). Verified scratch ChatGPT UI, loopback CLI, 1,759 web tests, builds, types, lint and quality gates. Python used TERM=xterm-256color and the flaky todo test passed with the remaining files on retry. No live account calls.
- Fixed the todo test startup race in tests/web/test_todo.py by waiting for input readiness before tool calls and resume checks. Reproduced with delayed startup, then 400 stress cases and full pytest passed (4,126 passed, 20 skipped), plus Ruff, basedpyright and changed-file gate.
- Summary review: web Auto clears the preference, legacy auto no longer blocks provider moves, and incompatible Azure overrides skip inherited summaries. Updated docs. Both gates, builds, types, lint, CLI checks, 1,760 web and 4,136 Python tests passed (20 skipped, full rerun after a transient file-search failure).
- Fixed the file-search test race in `tests/web/test_mentions.py`: scan polling now waits with a 10 s deadline instead of 20 undelayed requests. Checked against a scan slowed by 1 s.
- Anthropic adaptive thinking profiles accept reasoning_summary auto (model default), summarized or omitted via UI/CLI/env. Verified loopback CLI, profile tests, 1,761 web tests, builds, types, lint and both quality gates. No live Claude call.
- Gemini Interactions (`google`, not `google_gcp`) supports reasoning_summary auto/none in profiles, CLI and env. Verified signature-only tool turns, loopback CLI, 621 focused Python and 1,762 web tests, builds, types, lint and both quality gates. No live Gemini calls.
- Web server: `SameOriginMiddleware` (`web/api/origin.py`) checks Host and Origin for the whole app, WebSockets included; no per-router guards. Names other than localhost, IPs, `--host` and `--url` get 403. It is no login. `tests/conftest.py` makes `TestClient` use `http://localhost`.
- Moved Tool history to searchable Preferences; retained local storage, session indicator and Alt+Shift+H. Chrome CDP KeyH events toggled both ways and persisted; 1,763 web tests, lint, types, build and quality gate passed.
- Mac Chrome intercepted Option+Shift+H before DOM keydown. Switched Mac hint to Control+Shift+H, kept Option alias and enabled Preferences handling; verified browser key presses in chat and Preferences. Updated docs and regression tests.
