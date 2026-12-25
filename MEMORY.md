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
- `computer` tool: Linux driver not started; design, pitfalls and steps in `computer-linux.md`. macOS: elements scrolled out of an inner list of a WebKit page still count as visible. Direct Anthropic API untested (saved key rejected). (`computer.md`) [verified 2026-12-24]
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
- `.agents/memory/computer-linux.md`: handoff for a Linux driver: what to plug in, lessons, cua's Linux findings (unverified), steps, open decisions.

- Prior implementation/validation notes: `.agents/memory/2026-12-02.md` (session `root_path`, `explore_workspace` comma-joined root error, v0.70.0 release), `.agents/memory/2026-12-01.md` (gh-473 composer border/`InputGroup` variant, gh-475 Background tasks panel + ticker-thread fix-forward, PR #478 test fix), `.agents/memory/2026-11-29.md` (gh-466 `explore_workspace` restore, factory intake merge + single release approval, gh-460 rejected, v0.68.0 release), `.agents/memory/2026-11-28.md` (Codex-inspired harness pass + live checks + review fixes, `strict: false` on Responses tools, ChatGPT-Codex developer-input system prompt, v0.67.0 release), `.agents/memory/2026-11-20.md` (workspace file links + line targets, web chat-interface prompt, prompt compression, multi-install dialogs, `/factory` pipeline + learn passes, #449 `--doc` guides, #450 table scroll, #455 tool-less requests, v0.66.0 release), `.agents/memory/2026-11-18.md` (Codex client version, GPT-6.2 pricing, Chat Completions content filtering, Windows upgrade assistant, v0.65.0 release), `.agents/memory/2026-11-13.md` (#149 trace timeline, composer skill tags/draft, headless-check recipe, Settings add-dialog scrolling, OpenAI/Claude pricing refresh + Claude ID dedup, trace token column, releases v0.57–v0.62), `.agents/memory/2026-11-12.md` (web terminal/ConPTY, local session titles, badge centering, session-title UI, #169 kits, releases v0.53–v0.56), `.agents/memory/2026-11-10.md` (includes #292 interrupt cleanup, #199 status dashboard, #344 questionnaire). [verified 2026-11-12]

- `.agents/memory/2026-12-18.md`: shell-first tools (only `pbi-task` intercepted), NeMo STT, Kits, workspace Git, releases v0.71–0.73. [verified 2026-12-18]
- `.agents/memory/2026-12-20.md`: interact charts/KPIs/tables/visual fences, timeline and composer UI, test-suite splits, SessionStore mixins, quality gate, HTTP/WebSocket streaming, Gemini 4 pricing, HyperFrames. [verified 2026-12-20]
- `.agents/memory/2026-12-21.md`: chart axis fitting, Node 25+ `localStorage` test fix, composer focus, personal memory tool and settings, tool failure classification, streaming fence handling. [verified 2026-12-21]
- `.agents/memory/2026-12-22.md`: inline visual shorthand and fields, static slash-command catalog, `init`/`kits add` starter files, sidebar New session button, context usage colors, quick replies, `browser_use`. [verified 2026-12-22]

## December 19 carry-forward [verified 2026-12-19]
- v0.74.0 published. Context windows explicit, auto-compaction at 80%. Prompts omit automatic memory; slash commands resolve in session workspace.
- Web: turn_activity drives dots. Workspace media previews, shared lightbox, lazy Mermaid, dashboard filters and shared single-use web form/question lifecycle verified. A2UI v1 prototype only, not a runtime dependency.

- Recent changes: provider history preserves tool images and exact request shape (`tools.md`, `providers.md`); Windows and macOS desktop control live checks and caveats in `computer.md`. [verified 2026-12-24]

## Daily Log

### 2026-12-25

- #531: private child checkpoints in `child_conversations`, tool history from parent traces, shared web conversation with one card per call. Provider replay, repeat compaction, maintenance, background and interrupted calls tested; verified cross-process lock release after killing a worker. Full pytest passed on rerun including the flaky TTY test (20 skipped); 1,327 web tests, builds, types, lint and quality gates passed. [verified 2026-12-25]
- #531 review fixes: the sub-agent view stops a shell through the call that owns it (`toolCallSubAgentId`), Ctrl-C counts as interrupted, a failed save returns the answer without an ID and releases the claim, and every child request sends the child's session ID. Regression tests added; 1,328 web tests, lint, types, web and docs builds passed. Verified cache reuse on two live ChatGPT follow-ups and Stop in a Chrome harness against a real child shell. [verified 2026-12-25]
- Added standalone advisor; CLI discovery and live same-session critique → agreement passed. Orchestration left to separate workflow.
- Advisor uses opus-5.6 (ID `opus-5-5`); verified saved profile and agent discovery.
- Advisor can approve sound plans immediately; checked verdict rules and CLI discovery.
- /new-task validates the plan with advisor after scope approval; checked step order and approval gates.
- #530: dedicated Settings preserves live workspace and defers pending redirects; simplified dialogs, rows, loading states and metadata. Independent review approved; Chrome smoke, 1,331 web tests, 3,700 Python tests (20 skipped), lint/types/build and both quality gates passed.
- Completed sub-agent timelines place trailing work before the final answer per call. Replayed saved HTML order: user → collapsed work → answer. Regression, lint, typecheck, web build and critical quality gate passed.
- #530 shipping: escape remend’s literal delimiter tab in generated JS without changing its value. Combined timeline/UI build, 1,332 web tests, lint, types, quality and staged whitespace checks passed.
- Context run list: one row per run (agent, duration, cost); badge only for non-completed status, model/tokens stay in run details. 1,335 web tests, lint, types, build, quality gate and headless Chrome check passed.
- Context card moved from hover into the click menu above Runs; sub-agent and new-session views use the same menu without runs. 1,335 web tests, lint, types, build, quality gate and headless Chrome check passed.
- Context card shows cached share on the Input row (input already includes cached reads; hidden below 1%). 1,338 web tests, lint, types, build, quality gate and headless Chrome check passed.
- UI cleanup: Settings tab (`?tab=`) and dashboard view live in the URL; dashboard keeps four totals plus one chart whose legend shows period totals; secondary field help uses `shared/FieldHint`; `·` stays only in tool-call and timeline rows. 1,343 web tests, Python suite except the known macOS TTY failure, lint, types, builds and critical quality gate passed; checked in the browser in dark, light and 390px.
- Terminal Ctrl-C fix: `test_tty_task_accepts_input_and_ctrl_c` failed only when pytest ran as an `&` job, which ignores SIGINT; `tty` tasks and the web terminal inherited that. Separately, zsh in the web terminal never got a controlling terminal, so Ctrl-C did nothing. Both use `acquire_controlling_terminal`, which also resets SIGINT/SIGQUIT/SIGTSTP. Tests cover sh, bash and zsh. [verified 2026-12-25]
- Slide-deck UI review applied: slim global scrollbars plus `scrollbar-stable` on page scrollers; settings lists share `SettingsRow` (whole row opens, actions on top); Kanban and model-profile Delete lives in the "…" menu; on/off settings use `Switch`. `Card` drops bottom padding only for its own direct footer. 1,347 web tests, full Python suite, lint, types, build and critical quality gate passed; checked in Chrome in dark, light and 390px. [verified 2026-12-25]
- Sidebar session rows show only the title plus a running or unread marker at the right; the marker gives way to the "…" menu on hover so the title tooltip does not cover it. 1,348 web tests, lint, types, build, quality gate and Chrome check passed. [verified 2026-12-25]
- Collapsed Settings skips tooltip opening on restored focus. Regression failed before and passed after; Chrome confirmed focus retained with zero tooltips. [verified 2026-12-25]
- Settings focus suppression now applies only to collapsed clicks. Expanded-to-collapsed regression failed before and passed after; 1,350 tests, lint, types, build and quality gate passed. [verified 2026-12-25]
- Mermaid: progressive reveal with endpoint-aware connectors, raw/image copy and SVG/PNG downloads. Chrome verified menu and PNG with intercepted clipboard; regression test and independent follow-up review passed. [verified 2026-12-25]
- Mermaid reveal slowed to 440 ms steps, 640 ms fades and a 6 s stagger budget. Rebuilt; 1,350 tests, lint, types and quality gate passed.
- Live Mermaid waits behind a skeleton for a closed fence and SVG, then grows with each step. Chrome verified scroll-follow and manual scroll-away; added timeline regression. [verified 2026-12-25]
- Web tests: separated profile focus changes, awaited live highlighting and clipboard feedback, wrapped store reset, and scoped canvas/KaTeX settings. All 122 affected tests passed twice without warnings. [verified 2026-12-25]
- Live Mermaid gates the displayed answer at the fence through animation completion. Assistant rekeys retain renderId to avoid replay. Chrome timeline fixture verified continuous scroll, same SVG through persistence and final-only tail release. [verified 2026-12-25]
- Global sidebar history resolves live status through each workspace owner, not the persisted worker status. Regression reproduced before fix; 270 web backend tests, Ruff, types and quality gate passed. [verified 2026-12-25]
- Settings: centered form, filterable divided navigation, compact rows and Escape dismissal after nested controls. Advisor feedback applied; Chrome verified dark/light/Prism, mobile and Escape; settings regression tests passed. [verified 2026-12-25]
- Settings backdrop click uses the Close action. Chrome verified inner clicks stay open, first outside click dismisses Add Provider, next returns to sessions; 35 preference tests passed. [verified 2026-12-25]
- Settings opens via Ctrl/Command+comma, with a platform hint in the sidebar. Chrome verified both shortcuts and Escape return; 1,362 web tests, lint, types, build and critical gate passed. [verified 2026-12-25]
- v0.80.0 (#544): local validation and CI passed; verified PyPI upload, GitHub notes and tag e1a506d3. [verified 2026-12-25]
- Removed stray Claude worktree gitlink and ignored local worktrees. Checkout cleanup reproduced exit 128 before fix, passed afterward; quality gate passed. [verified 2026-12-25]
- Configured Bun security updates for root and webapp; YAML and lockfile checks passed, quality gate found no applicable files.
- Composer history skips synthetic background task results without changing the timeline. History and ArrowUp regressions, lint, types, build and critical quality gate passed.
- Session screen redesign: header replaced by a title line and a status line under the composer; one activity line per turn that folds steps and notes at the end; prompt ticks on the right edge; restyled visual and `interact` blocks. 1,377 web tests, 3,709 Python tests (20 skipped), lint, types, builds and both critical quality gates passed. Checked in dark, light, Prism and 390px; streamed updates took 10.8 ms instead of 12.8 ms (median, production build, 557 items). Details in `web.md`. [verified 2026-12-25]
- Selection menu redesign: one 30px strip with a notch on the quoted text, opening zoom, and a compact comment field that keeps the quote marked. Browser verified dark/light/Prism, 360px and top edge; web tests, lint, types, builds and critical quality gate passed. [verified 2026-12-25]
- App-wide hover: new `--hover` token replaces muted/accent hover fills (dark popover contrast 1.09 to 1.59). Browser verified dark/light/Prism; 1,379 web tests, lint, types, build and critical quality gate passed. [verified 2026-12-25]
- Image preview: dragging with mouse or pen pans a zoomed image or diagram; touch keeps native scrolling, and a click without movement still fits. Browser-pane drag verified; 1,380 web tests, lint, types, build and critical quality gate passed. [verified 2026-12-25]
- Image preview: right-click zooms out one step; at fit size and on touch long press the browser menu stays. Browser pane verified; 1,381 web tests, lint, types, build and critical quality gate passed. [verified 2026-12-25]
- Composer focus ring (3px) no longer touches the status line hover fill: the line sits 4px lower (6px gap). Browser measured with real focus; 1,381 web tests, lint, types, build and critical quality gate passed. [verified 2026-12-25]
- Chat file picker uses maintenance-managed `web_uploads` and passes paths via hidden prompt context; clipboard images remain native. Upload, cleanup, checkpoint and replay tests, 1,381 web tests, lint, types, build and both quality gates passed. [verified 2026-12-25]
- Choosing files in the chat picker returns focus to the message box. Regression failed before and passed after; browser typing after a simulated selection verified; 1,382 web tests, lint, types, build and critical quality gate passed. [verified 2026-12-25]
- Composer: Ctrl/Cmd+Z right after attaching takes back the whole paste or file selection; double Escape detaches the newest snippet or file (`useAttachmentKeys`, replaces `usePasteSnippetKeys`). Browser keys verified; 1,385 web tests, lint, types, web and docs builds and critical quality gate passed. [verified 2026-12-25]
- Sent chat files: managed paths in hidden context supply live and saved attachment cards, previews and downloads; expired names remain. Chrome verified saved text preview; attachment tests, 1,386 web tests, lint, types, builds and both quality gates passed. [verified 2026-12-25]
- Closed sidebar shows only the floating expand button and takes no layout space; page titles indent to clear it via `in-data-[sidebar-state=collapsed]`. The collapsed New session button, nav icons and Settings icon are gone (hover peek or shortcuts instead). Browser verified at 1024px and 375px; 1,383 web tests, lint, types, build and critical quality gate passed. [verified 2026-12-25]
- Clicking Sessions, Kanban or Dashboard in the hover-opened sidebar pins it open, like the expand button; modified clicks (new tab) do not. Browser verified in dark mode; 1,387 web tests, lint, types, build and critical quality gate passed. [verified 2026-12-25]
- Sidebar header motion: content is laid out at its final width (`--sidebar-width`, 80vw on phones) and uncovered; the workspace name stays put, and on pin the button slides behind it to the right while the logo fades into its place (`SIDEBAR_MOTION`, 300 ms, off with reduced motion). Browser frames measured; 1,388 web tests, lint, types, build and critical quality gate passed. [verified 2026-12-25]
- One `AppSidebarLayout` route in `AppShell` wraps every page (each page used to mount its own sidebar), so pinning from a section click animates like the button. Page chunks preload 1.5 s after startup, and the button animates only `width` because `left` plus `translate` drifted on busy frames. Browser frames measured with a real session; 1,389 web tests, lint, types, build and critical quality gate passed. [verified 2026-12-25]
- Kanban and Dashboard share `shared/PageHeader`: 48px, level with the sidebar header and its line; the title indents past the floating button when collapsed (on the `h2`, since `sm:px-6` beats an indent on the header). Browser verified at 1024px and 375px; 1,389 web tests, lint, types, build and critical quality gate passed. [verified 2026-12-25]

- Clarified TODO step granularity and immediate updates in AGENTS.md; diff check and quality gate passed (Markdown only).
- Compressed tracking rules; verified markers, diff and quality gate.
