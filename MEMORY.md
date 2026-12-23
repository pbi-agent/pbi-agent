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
- `.agents/memory/tools.md`: shell, read_media, `browser_use`, background shell, `allowed_tools`, patching, MCP.
- `.agents/memory/runtime.md`: prompt assembly, catalogs, sub-agents, commands, replay, hooks, sandbox/init, branding.
- `.agents/memory/web.md`: API contracts, web sessions, channels, events, timeline, UI quirks, composer, follow-ups.
- `.agents/memory/computer.md`: `computer` tool decisions, macOS and Windows desktop pitfalls, provider image limits.

- Prior implementation/validation notes: `.agents/memory/2026-12-02.md` (session `root_path`, `explore_workspace` comma-joined root error, v0.70.0 release), `.agents/memory/2026-12-01.md` (gh-473 composer border/`InputGroup` variant, gh-475 Background tasks panel + ticker-thread fix-forward, PR #478 test fix), `.agents/memory/2026-11-29.md` (gh-466 `explore_workspace` restore, factory intake merge + single release approval, gh-460 rejected, v0.68.0 release), `.agents/memory/2026-11-28.md` (Codex-inspired harness pass + live checks + review fixes, `strict: false` on Responses tools, ChatGPT-Codex developer-input system prompt, v0.67.0 release), `.agents/memory/2026-11-20.md` (workspace file links + line targets, web chat-interface prompt, prompt compression, multi-install dialogs, `/factory` pipeline + learn passes, #449 `--doc` guides, #450 table scroll, #455 tool-less requests, v0.66.0 release), `.agents/memory/2026-11-18.md` (Codex client version, GPT-6.2 pricing, Chat Completions content filtering, Windows upgrade assistant, v0.65.0 release), `.agents/memory/2026-11-13.md` (#149 trace timeline, composer skill tags/draft, headless-check recipe, Settings add-dialog scrolling, OpenAI/Claude pricing refresh + Claude ID dedup, trace token column, releases v0.57–v0.62), `.agents/memory/2026-11-12.md` (web terminal/ConPTY, local session titles, badge centering, session-title UI, #169 kits, releases v0.53–v0.56), `.agents/memory/2026-11-10.md` (includes #292 interrupt cleanup, #199 status dashboard, #344 questionnaire). [verified 2026-11-12]

- `.agents/memory/2026-12-18.md`: shell-first tools (only `pbi-task` intercepted), NeMo STT, Kits, workspace Git, releases v0.71–0.73. [verified 2026-12-18]
- `.agents/memory/2026-12-20.md`: interact charts/KPIs/tables/visual fences, timeline and composer UI, test-suite splits, SessionStore mixins, quality gate, HTTP/WebSocket streaming, Gemini 4 pricing, HyperFrames. [verified 2026-12-20]
- `.agents/memory/2026-12-21.md`: chart axis fitting, Node 25+ `localStorage` test fix, composer focus, personal memory tool and settings, tool failure classification, streaming fence handling. [verified 2026-12-21]
- `.agents/memory/2026-12-22.md`: inline visual shorthand and fields, static slash-command catalog, `init`/`kits add` starter files, sidebar New session button, context usage colors, quick replies, `browser_use`. [verified 2026-12-22]

## December 19 carry-forward [verified 2026-12-19]
- v0.74.0 published. Context windows explicit, auto-compaction at 80%. Prompts omit automatic memory; slash commands resolve in session workspace.
- Web: turn_activity drives dots. Workspace media previews, shared lightbox, lazy Mermaid, dashboard filters and shared single-use web form/question lifecycle verified. A2UI v1 prototype only, not a runtime dependency.

## Daily Log

### 2026-12-23
- `browser_use` review fixes for PR #516: scripts that throw a `SyntaxError` run once, self-redirecting pages have an overall wait limit, `events` never enables `Fetch`, `Debugger` or `WebAuthn`, rejected values stay out of traces, Space and Shift+symbol keys work, and replay no longer scrolls the page. Live tests pass on Windows in Chrome 159 and Edge; new tests fail on the old source. Ruff, basedpyright, docs build and diff gate passed. Full Python suite on Windows has about 29 failures (paths, CRLF, symlinks, flaky session history), also seen on the parent commit. [verified 2026-12-23]
- Settings describes `browser_use` as "Control your running Chrome." (user decision); setup steps stay in the docs. Settings tests, lint, typecheck and web build passed. [verified 2026-12-23]
- Tool images survive between turns: the runtime stores every tool image and logs `image_upload_ids` with the call (CLI too); history rebuild puts them all back. No count limit, because dropping older ones breaks the prompt cache (user decision). Only for the same provider and model, and only if it answered after the image; otherwise a note. Provider suites, history tests, basedpyright, Ruff and diff gate passed; replayed a real session copy. Details in `tools.md`. [verified 2026-12-23]
- Rebuilt Chat Completions history now repeats the live messages exactly, so the prompt cache holds between turns: text beside tool calls stays on the call, arguments keep their original string, and `content` is left out when the model sent none. Text is also kept for the other providers. `tests/session_history/test_prompt_cache.py` guards it; a real Copilot session rebuilt identically. History tests, provider suites, basedpyright, Ruff and diff gate passed. [verified 2026-12-23]
- Anthropic prompt cache verified live (Haiku 5.5, own key): finished turns are replayed from their logged requests, thinking and signatures included, so every request across turns read the full previous prompt (before: 3,005 and 1,435 tokens lost at turns 2 and 3). `block_binding: drop_block` keeps sessions working after `AGENTS.md` or tools change. Logged JSON keeps key order; sorting it broke the cache on tool calls with two or more arguments. Haiku 5.5 now gets adaptive thinking and the profile's effort. [verified 2026-12-23]
- ChatGPT prompt cache checked live (GPT-6 Luna, 6.1 Terra, 6.2 Sol) and against the Codex source: rebuilt prompts repeat the earlier ones exactly. Fixed: a background result woke the session on the default profile, without `interact` and with stale tool history; it now keeps the session's own. `tests/web/test_background_tasks.py` guards it. The ChatGPT `cached_tokens` figure is not proof of a hit, see `providers.md`. Web tests, Ruff, basedpyright and diff gate passed apart from known Windows failures. [verified 2026-12-23]
- User decision: a session keeps the exact system prompt of its first message for life, for every provider; memory, `AGENTS.md`, profile and date changes wait for a new session. Only `/reload` rebuilds it. Hook output and skills, commands or agents the prompt lacks go at the end of that user message and replay with it. Checked live on Anthropic, ChatGPT and Copilot (GPT and Claude) with rules, memory and hooks changing between turns. Copilot GPT now sends the prompt as a developer message: 2,856 tokens per request were never cached. Details in `runtime.md`. [verified 2026-12-23]
- `On PATH` in `<system_info>` leaves out `python`/`python3` when they are Microsoft Store placeholders: aliases under `WindowsApps` are listed only if `--version` succeeds (a real Store Python has the same 0-byte alias). Prompt tests (one path-separator failure, also on the parent commit), Ruff, basedpyright and diff gate passed; checked live. [verified 2026-12-23]
- `bun run quality:ci` works on Windows: the script calls `uv run python` (uv's Windows venv has no `python3`) and the gate writes stdout as UTF-8. Diff, full and JSON runs, 28 gate tests, Ruff and basedpyright passed. [verified 2026-12-23]
- `bun run web:api-types` also calls `uv run python` now; its output is unchanged on Windows. Checked on Bun 1.5.0: codegen tests, lint, typecheck and both gates passed. Four web tests (`RunDetailModal`, `SessionStatusDialog` x2, `UsageBar`) fail on a French Windows locale, on Bun 1.4.4 too: they expect `1,234`. A missing `pele` import means `node_modules` is stale; run `bun install --frozen-lockfile`. [verified 2026-12-23]
- Added the `computer` tool: desktop control on macOS and Windows, off by default and switched on per model profile, with limits in Settings > Computer use and `pbi-agent config computer`. Also fixed tool images for Copilot, Vertex and OpenAI Responses, and image bytes in traces and compaction prompts. An independent review found 12 defects and the live run after it 4 more, all fixed with tests. Python 3,263 passed except the known TTY timeout, web 1,198 tests, static checks, builds, docs and both gates passed. Live on macOS with GPT-6.3-Astra, Claude Haiku 5.5 (Copilot) and Gemini 4 Neon; Windows only simulated. Details: `.agents/memory/computer.md`. [verified 2026-12-22]
- `computer` review fixes for PR #518: a crashed helper is closed before the error is reported, because its output ends before the process does and the retry then waited out the full timeout (failed the Windows CI job). Single background keys that need Shift (`A`, `?`) go out as characters on Windows. Both new tests fail on the old source. `tests/computer` without the live tests, related tool and settings tests, Ruff, basedpyright and diff gate passed on Windows. [verified 2026-12-23]
- `computer` used for real on Windows 11 (three displays, 125% and 100% scaling): Edge, WPF, Windows Forms and Calculator, in the background and full screen, plus the Stop button and Esc from the web chat. Claude Haiku 5.5 (direct Anthropic API) and GPT-6.2 Sol (ChatGPT) each finished an eight-step form, checked by the page's own event log. Fixed: asking for a closed window by title no longer starts the app again; closing the last window no longer promises a next one; clearer errors for changed titles and elements out of view. Known: browser menus show their shadow as a black border in background screenshots. [verified 2026-12-23]
- Merged the tool-image replay with `computer`: traces no longer hold image bytes, so replayed Anthropic turns get them back from the stored uploads (`restore_image_blocks`), or fall back to a rebuild with a note. Responses history keeps the image `detail`; Vertex history sends images as `functionResponse.parts`, like the live turn. Checked live over two turns on Anthropic and ChatGPT: the model still saw the first screenshot, 91% and 97% of the prompt came from the cache. The 80-image compaction limit counts only the current turn, so a long session with many screenshots can still pass Claude's 100 images per request (open). [verified 2026-12-23]
- Added `/new-task` with scope and shipping approvals and sub-agent review. Verified command discovery and dependencies; quality gate passed (Markdown only).
- Expanded `/new-task` input sources; verified updated slash command discovery.
- Condensed `/new-task`; checked workflow references and approval wording against original.
- #519: Named the `pbi-agent` CLI as the harness runner in the default prompt. Prompt tests, Ruff, basedpyright and diff gate passed.
- #517: Global sidebar history, workspace/date grouping, switch-on-open and batched activity lookups. Review cleared; 1,212 frontend tests, 266 web backend tests and quality gates passed. Full pytest blocked by HEAD prompt literal mismatch and intermittent file-search test (passed focused).
- #517 follow-up: Group sessions tooltip, Date/Workspace labels and independent collapsible groups. Review, 1,212 web tests, lint, types, build and diff gate passed.
- #517: Compact basename-only workspace headings with trailing chevrons; full paths retain group identity. Review, 1,213 frontend tests, lint, types, build and diff gate passed.
- #517: Local Today/Yesterday headings refresh at midnight without changing group keys. LA and Tokyo rollover tests, lint, typecheck, build and diff gate passed.
- #517: Sidebar and search page 50 sessions at a time with Load more and API offsets. 1,215 frontend and 91 focused Python tests, static checks, build and both quality gates passed.
- Shipping #517 with the approved prompt and new-task commits: aligned prompt assertion with plain CLI wording; 70 prompt tests passed.
- v0.75.0 (#521) published to PyPI and GitHub, tag and notes verified. Local suites and CI passed; run 51366766815 succeeded after intermittent AppSessionsContextPanel.test.tsx:125 failure on first release run.
