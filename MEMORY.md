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

## Daily Log

### 2026-12-19
- macOS workspace picker uses osascript instead of request-thread Tk. 246 web server tests, Python static checks, AppleScript compile and simulated worker cancellation passed. [verified 2026-12-19]
- Shell card now uses Stop like Background tasks. All 976 web tests, lint, typecheck and build passed. [verified 2026-12-19]
- Working counts use ordinary text between digit transitions. Chromium verified matching text positions and reduced-motion behavior. [verified 2026-12-19]
- Image previews and status now sit between queued follow-ups and the message input. Verified markup order and rebuilt asset references. [verified 2026-12-19]
- Chat Files previews support images, video and audio via workspace-scoped range responses. 978 web tests and Chromium PNG sizing, WebM/WAV playback and seeking passed. [verified 2026-12-19]
- SVG line targets show source; tree picks restore the image. Regression reproduced before fix; lint, typecheck and build passed. [verified 2026-12-19]
- Rebuilt media previews with the updated attachment composer. All 979 frontend tests, lint and typecheck passed. [verified 2026-12-19]
- Session history dots use app-wide turn updates after background result handoff. Wake regression, 980 web tests and Chromium focus/navigation checks passed. [verified 2026-12-19]
- Failed automatic follow-ups recheck turn readiness; workspace tabs share completion acknowledgments via BroadcastChannel. Missing-image queue, background wake and two-tab ordering regressions passed. [verified 2026-12-19]
- Session dots now consume explicit turn_activity events, independent of lifecycle status. Replay and lifecycle isolation, 982 web tests and 2,622 Python tests passed (11 skipped). [verified 2026-12-19]
- Composer, sent attachments and read_media share ImageLightbox. Chromium verified zoom, wraparound navigation, reset and Escape with a tool-event fixture; frontend tests and build passed. [verified 2026-12-19]
- Assistant Markdown resolves relative images via workspace media. Chromium decoded all four proof PNGs; 985 web tests, lint, typecheck and build passed. [verified 2026-12-19]
- ImageLightbox keeps focus at zoom limits and permits native single-image panning. Chromium, 987 frontend tests, lint, typecheck and build passed. [verified 2026-12-19]
- All 73 bundled models have explicit context windows (65 models.dev matches, 8 retained limits). Catalog integrity, 176 targeted tests and Python static checks passed. [verified 2026-12-19]
- Auto-compaction defaults to 80%; updated CLI, settings and docs. Full pytest (with skips), 987 web tests, static checks and both builds passed. [verified 2026-12-19]
- Working ticker and generic tool results use per-tool icons. 992 web tests passed; after static lookup refinement, 122 targeted tests, lint, typecheck and build passed. [verified 2026-12-19]
- Frontend recognizes only the six registered built-ins; Git preview no longer depends on file-edit tool metadata. 981 web tests, lint, typecheck and build passed. [verified 2026-12-19]
- Resolved #509 conflicts by rebuilding combined assets with Bun 1.4.4. Asset references, catalog comparison and 176 Python tests passed. [verified 2026-12-19]
- Background task cards keep expanded output mounted through terminal states and guard against stale polling. Chromium focus, scroll and reduced motion, 993 web tests, lint, typecheck and build passed. [verified 2026-12-19]
- Final task output retries after 1, 2 and 4 seconds, then offers manual retry. Reproduced both failures before fix; 995 frontend tests, lint, typecheck and build passed. [verified 2026-12-19]
- Restored task card edits from session history after worktree deletion. 995 web tests, lint, typecheck, build and asset checks passed. [verified 2026-12-19]
- Dashboard defaults to UTC token trends with separate Data tables. Chromium desktop/mobile fixtures, 999 web tests, lint, typecheck and pinned Bun build passed. [verified 2026-12-19]
- Added daily model/type stacks, shared provider/model/status filters and activity KPIs. Chromium previews, 1,000 web tests, 2,622 Python tests (11 skipped), static checks, API types and build passed. [verified 2026-12-19]
- Separated model and token palettes. Chromium verified six distinct rendered colors; 1,001 web tests passed, then 8 dashboard tests, lint, types and build after fallback refinement. [verified 2026-12-19]
- Added dashboard bar hover/focus tooltips. Chromium verified edge positioning at 375/1100px; 1,003 web tests, lint, typecheck and build passed. [verified 2026-12-19]
- All Runs links to sessions in the active workspace. Chromium desktop/mobile, 2,622 Python tests (11 skipped), static checks and build passed; 1,005 web tests passed on rerun after known SessionPage line-jump flake. [verified 2026-12-19]
- Mermaid fences use lazy Pele with source fallback. Chromium rendered all nine reference diagrams at 375px without page overflow; 1,007 web tests, lint, types and build passed. [verified 2026-12-19]
- OpenAI usage caps now report reset delays without follow-up tracebacks. Mock HTTP/WebSocket regressions, 1,061 targeted tests (2 skipped) and Python static checks passed. [verified 2026-12-19]
- v0.74.0 (#514) merged and published. 2,623 tests passed (11 skipped), CI, PyPI, tag and GitHub notes verified; checkout cleanup warned about a missing .claude/worktrees submodule URL. [verified 2026-12-19]
- Removed interactive clarification guidance from generated prompts without changing tool availability. Prompt/session tests and Python static checks passed. [verified 2026-12-19]
- Web chat prompt mentions fenced Mermaid diagrams. 77 prompt tests and diff check passed. [verified 2026-12-19]
- Restored reader context alongside Mermaid rendering; 77 prompt tests passed. [verified 2026-12-19]
- Slash commands resolve in the session workspace for both runtimes. Both conflicting-directory regressions failed before the fix; 198 tests and Python static checks passed. [verified 2026-12-19]
- Raw Files previews fill the resizable pane without the tool snippet height cap. Chromium layout fixture verified final-line scrolling at three heights; lint, types and build passed, as did all 1,007 web tests on rerun after the known line-jump flake. [verified 2026-12-19]
- Sub-agent prompt requires explicit delegation; removed auto-match rule. 77 prompt tests and Python static checks passed. [verified 2026-12-19]
- Removed automatic MEMORY.md inclusion from both prompt builders. 68 prompt/init tests and Python static checks passed. [verified 2026-12-19]
- Added interactive web-only `ask_form` on shared single-use prompts. Isolated A2UI v1 custom binding worked; no runtime added. Python 2,632 passed/11 skipped, web 1,011 passed, static checks, builds and Chrome form fixture passed. [verified 2026-12-19]
