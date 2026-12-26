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

## Daily Log

### 2026-12-26

- Workspace panel redesign: Files, Changes, Todo, Tasks and Terminal share one card with animated tabs and a full mode (`F`, `Esc` steps back). Diff and full file are one page that unfolds around the line being read; Changes shows all changed files in one scroll with viewed marks; comments on lines go into the message. New `GET /api/files/changes`, `whole_file` on `/api/files/diff`. 1,471 web tests, 3,717 Python tests (20 skipped), lint, types, web and docs builds and both critical quality gates passed. Built app driven in Chrome in dark, light, Prism, 390px and reduced motion, and with one live agent turn. Details in `web.md`. [verified 2026-12-26]
- Git workflow design (steps 1 and 2 built, rest proposed): `.agents/design/git-workflow.md` with a clickable prototype next to it. pbi-agent serves many projects and users: features must adapt to the repository and never copy the habits of this one (user decision). Steps follow from the repository, a team adds project commands. Restore points through a temporary index (31 ms on this repository) carry undo; `git merge-tree` finds conflicts without touching files. [verified 2026-12-26]
- Git step 1: commit from the Changes tab with a written message, leave files out, undo, take back, discard, latest commits, start a repository; setting **Commit messages**. 1,495 web tests, all Python tests, quality gates and builds passed; driven live with real messages (about 3 s each) in dark, light and 390 px. Details in `web.md`. [verified 2026-12-26]
- Git step 2: branch switcher (`Alt+Shift+G`), files that wait on their branch, push, commit and push, get new commits, catch up with the main branch, ways out of protected branches, late pushes, clashes and conflicts. 1,515 web tests and all Python tests passed; driven live against a protected server and a second clone, also at 390 px. Details in `web.md`. [verified 2026-12-26]
- Worktree sessions: a session can work in a git worktree of its own under `~/.pbi-agent/worktrees/` (user request). Choice in the status line before the first message (`Alt+Shift+W`), default in **Settings → New sessions** (project folder). Details in `web.md`. [verified 2026-12-26]
- Git step 3: pull requests through `gh` (open with written text, checks, merge, back to main) and `step:` in project commands. Driven live only against a stand-in for `gh`; reading was tried on the real one. Details in `web.md`. [verified 2026-12-26]
- Deleting an idle session works without a restart: its chat is closed first. A working one is still refused. Tests in `tests/web/test_delete_sessions.py`. [verified 2026-12-26]
- Worktrees start without a branch (compared with Codex and opencode, both use `git worktree add --detach`; clone in `~/workspace/opencode`). The first commit starts a branch with a name suggested by the model; one menu for project folder, new and existing worktrees; `from <branch>` replaces the branch button for a new worktree. No setup command for new worktrees: the agent installs what it needs by itself (user decision). Still open from that comparison: moving a running session into a worktree, a page to manage worktrees. Driven live with real messages, in light and at 390 px. [verified 2026-12-26]
- Footer under the chat stays in one row at any width and gives up details in steps; in windows below 640 px an open sidebar covers the page instead of squeezing it (user requests). Checked live at 160 widths between 250 and 890 px. Details in `web.md`. [verified 2026-12-26]
- Scheduled tasks (user request): a prompt, model profile and cron time per workspace, page **Scheduled** with history and session links, `pbi-agent schedules`, creation from chat. Runs only while the web app has the workspace open; `schedules run` works without it. Proposed next: a worktree per run, results to Telegram, pause after repeated failures. Driven live with real runs on schedule, stop, time limit, restart, catch-up and creation from chat, in dark, light and 390 px. Details in `web.md`, user docs in `docs/scheduled-tasks.md`. [verified 2026-12-26]
- `bun run web:api-types` opened the real `~/.pbi-agent/sessions.db` and added new columns to it, which made a running older app answer 500 (`SessionRecord(**row)`). The script now uses a scratch database, and sessions ignore unknown columns. Merely importing the tool registry in a folder with `.agents/agents` opens the database: set `PBI_AGENT_SESSION_DB_PATH` for any script outside of tests on a branch that changes the schema. [verified 2026-12-26]
- Fixes from the review of PR 546: edits of a scheduled task apply to its current row in one transaction (`update_schedule(schedule_id, change)`), so they cannot bring back a claimed time; runs keep their own `deadline_at`; the latest result is the one that ended last. Regression tests in `tests/session_store/test_schedules.py`; full pytest, Ruff, types and quality gate passed. [verified 2026-12-26]
- Footer names the workspace at all times; its menu (`WorkspacePicker`) lists recent ones and opens any folder, next to a small menu with a **Worktree** switch and existing worktrees, one `WorktreeIcon` everywhere (user request, after Codex and Claude). Connection dot removed: notices above the chat already tell about problems. Fixed: a chosen worktree survived a workspace switch; `fitRow` rounded names down. 1,570 web tests, lint, types, quality gate, web and docs builds passed; driven live in dark, light and 390 px. [verified 2026-12-26]
- Branches share `~/.pbi-agent/sessions.db`: columns from `feat/scheduled-tasks` crashed every session list here. TEMPORARY fix for local development only: `_session_record` in `storage/sessions.py`; use `PBI_AGENT_SESSION_DB_PATH` when a branch changes the schema. Checked with a copy of the real database. [verified 2026-12-26]
- Pull request line: failed checks link to their page (a list for several), checks are read every 15 s while they run (user requests). Fixed a page crash in code colors, see `web.md`. An icon that moves into a shared chunk can rename ~690 bundle files: check `git status` after `web:build`. [verified 2026-12-26]
- Git steps that change something on the server end with a link to the result (user decision: every important step gets the relevant link). Local steps get none. Details in `web.md`. [verified 2026-12-26]
- Changes list: `arrangeChanges` gives list and page one order, as a folder tree or flat (`grouping` preference, `G`); `A` folds all files (user requests). [verified 2026-12-26]

- Full-mode Chat in WorkspacePanel matches 26px tabs; verified identical label positions in isolated Chrome header. Build, lint, typecheck and quality gate passed; 1,589 web tests passed.
- PR #545: server-selected workspace roots and shared realpath containment for previews/Git; 380 web tests, Ruff, basedpyright and quality passed. CodeQL rerun pending on GitHub.
- Conflicts of a pull request go to the agent (user request): `requestTask` in `nextStep.ts` picks what **Fix** in the pull request line does (conflicts, review, failed checks), unless it is the next step already. 1,591 web tests, lint, types, quality gate and builds passed; driven live against a stand-in for `gh`. [verified 2026-12-26]
- PR 546 merged with master and the conflict action: bundle and API types built anew, full Python tests, 1,629 web tests and all gates passed. [verified 2026-12-26]
