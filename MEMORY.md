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
- `.agents/memory/2026-12-30.md`: provider streaming and retries, `reasoning_summary`, sub-agent steering, composer and replies, same-origin checks, keep-awake, test races. [verified 2026-12-30]

## Daily Log

### 2026-12-31

- Landing page `site/` on pbi-agent.com (Cloudflare Worker `pbi-agent-site`, `deploy-site.yml`) and docs on doc.pbi-agent.com (GitHub Pages, base `/`). New mark: one stem, bowl and dot for p, b and i, used on the site and docs; the app and README still have the old logo. Build, lint, types, docs build, both quality gates, Ruff, basedpyright and Chrome checks at 390 to 1,920px passed.
- Landing page screenshots: captured natively per display width, content capped at 110rem, `sizes` corrected (a 2,560px screen got the 1,440px file stretched). Chrome picks a file at least as wide as shown at 390@3x to 2,560@1x.
- Landing page copy talks about outcomes, not instructions or internals (user decision). New section on Interactive mode with a real report and form. Site build, lint and Chrome at 390 to 2,560px passed.
- Docs: dedicated Interactive Mode and Visuals pages with a real picture (light, dark, phone) and JSON for every question and visual, linked from the landing page. `docs/tools.md` keeps a short section. `tests/test_interact.py` validates every example and fails when a kind has none. Docs and site builds, lint, Ruff, basedpyright, quality gate, related tests and Chrome at 320 to 2,560px passed.

### 2027-01-02

- Session menu (`SessionMenu.tsx`, design A chosen by the user): `SessionControls` joins the workspace panel button and `⋮` in the corner of the chat. Both are ghost buttons like the sidebar button on the left, without a resting background (user decision). Pin, rename and delete share `useSessionRecordActions` with the sidebar. The transcript hands `TranscriptControl` (turns, jump, find) to the menu by `controlRef`. Find (`transcriptSearch.ts`) marks DOM ranges with CSS highlights, so folded steps are not searched. Printing: `print.css` plus light theme in `usePrintLayout`. Real Chrome at 1200px and 360px in all themes, 1,782 web tests, lint, types, build, docs and changed-file gate passed.
- One session menu for the chat and the session list (`SessionActionsMenu.tsx`; user decision): the list leaves out Outline, Find and Print, and offers a new window only for the current workspace. Rename is a dialog in both. New Fork action copies the whole session: `POST /fork` without `message_id`; fork and session detail accept `scope=global`. Real Chrome incl. another workspace and a peeking sidebar, full Python suite, 1,781 web tests, Ruff, types, lint, builds, docs and changed-file gate passed.
- Session menu review fixes: text that still loads is copied through a promise in `ClipboardItem` (`writeClipboardText`; Safari needs the write to start in the click), Copy reads the turns when it is chosen, and find adds ranges to `Highlight` one by one (Chrome fails between 50,000 and 100,000 arguments). Safari itself not tested. Regression tests failed before and pass after.
- Opening a new session database retries the WAL switch for 5 seconds (`Database._enable_wal`): SQLite refuses it at once, ignoring `busy_timeout`, while another connection writes. This failed the first v0.91.0 Release run. Four racing connections: 158 of 7,644 opens failed before, 0 of 6,900 after. Regression test, full Python suite, Ruff, types and both quality gates passed.
