# MEMORY.md

Index of durable project memory, preloaded into every main-agent session (first 200 lines / 25 KB only). Keep it short: goal, top rules, open follow-ups, links. Details live in `.agents/memory/*.md`. Conventions already in `AGENTS.md` or config are not repeated here.

Entry shape: rule/fact — why/evidence — `[verified YYYY-MM-DD]` or `[unverified]`. Untagged entries predate this convention (migrated 2026-11-07).

## Current Focus
- Memory redesign (2026-11-07): index + topic pages, capped injection; memory rules and session-DB query guidance live only in `AGENTS.md`, never in the system prompt code (user decision). [verified 2026-11-07]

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
- Unverified on real hosts: Windows self-update path; Linux GUI browser launch. (`tooling.md`)
- Background tasks: Windows `tty` (ConPTY) unsupported; 46 catalog entries lack `context_window` (user adds them); single-turn end-of-turn wait has no time cap and wake turns are not persisted (open design calls). (`tools.md`)
- Web tests flaky under load: `SessionPage.test.tsx` "jumps to the linked line..." and one unhandled error, 2 of 6 full runs during gh-473, not reproduced after. [unverified]
- Composer: dark shell-mode border (`chart-4`, 2.57:1) is fainter than the raised idle border after gh-473. (`web.md`)
- Tests write to real `~/.pbi-agent/auth.json` (and a `sessions.db`): `tests/conftest.py` lacks `PBI_AGENT_AUTH_STORE_PATH` isolation. Until fixed run pytest with `HOME=<scratch>`. [verified 2026-11-28]

## Topic Pages
- `.agents/memory/tooling.md`: Ruff exceptions, tool pins, test hygiene, releases, upgrade, security.
- `.agents/memory/providers.md`: provider internals, Copilot, xAI, models/pricing, reasoning, OpenAI/ChatGPT, Google.
- `.agents/memory/tools.md`: explore_workspace, shell, background shell, `allowed_tools`, patching, MCP.
- `.agents/memory/runtime.md`: prompt assembly, catalogs, sub-agents, commands, replay, hooks, sandbox/init, branding.
- `.agents/memory/web.md`: API contracts, web sessions, channels, events, timeline, UI quirks, composer, follow-ups.

- Prior implementation/validation notes: `.agents/memory/2026-11-29.md` (gh-466 `explore_workspace` restore, factory intake merge + single release approval, gh-460 rejected, v0.68.0 release), `.agents/memory/2026-11-28.md` (Codex-inspired harness pass + live checks + review fixes, `strict: false` on Responses tools, ChatGPT-Codex developer-input system prompt, v0.67.0 release), `.agents/memory/2026-11-20.md` (workspace file links + line targets, web chat-interface prompt, prompt compression, multi-install dialogs, `/factory` pipeline + learn passes, #449 `--doc` guides, #450 table scroll, #455 tool-less requests, v0.66.0 release), `.agents/memory/2026-11-18.md` (Codex client version, GPT-6.2 pricing, Chat Completions content filtering, Windows upgrade assistant, v0.65.0 release), `.agents/memory/2026-11-13.md` (#149 trace timeline, composer skill tags/draft, headless-check recipe, Settings add-dialog scrolling, OpenAI/Claude pricing refresh + Claude ID dedup, trace token column, releases v0.57–v0.62), `.agents/memory/2026-11-12.md` (web terminal/ConPTY, local session titles, badge centering, session-title UI, #169 kits, releases v0.53–v0.56), `.agents/memory/2026-11-10.md` (includes #292 interrupt cleanup, #199 status dashboard, #344 questionnaire). [verified 2026-11-12]

## Daily Log

### 2026-12-01
- gh-473 shipped via `/factory` (PR #474, merge `4ef14250`): `InputGroup` dims only when its control is disabled (was any disabled descendant, so a disabled mic dimmed the enabled composer); new opt-in `variant="raised"` + `hoverBorder` used by the composer; one `inputStateBorder` in `Composer.tsx` (processing > interactive > recording > shell). Lint rule `shadcn/no-restyle` rejects color/border/shadow classes on `InputGroup` via `className`: add a variant instead. Measured light/dark/prism: placeholder 4.76/7.14/9.83, idle edge 3.38/5.14/4.35. test:web 945, lint, typecheck, ruff, basedpyright, bundle (bun 1.4.4) passed; pytest 2711 passed, 1 failed (see follow-ups). Screenshots attached to the PR as a comment through Claude in Chrome (temp file input + synthetic `paste` on the comment textarea; `gh` cannot upload images). [verified 2026-12-01]
- Applied gh-473 learn proposal 1 only (human decision): `shadcn/no-restyle` bullet in `AGENTS.md` Frontend UI Conventions. Proposals 2 to 6 not applied. Task screenshots removed from the repo. [verified 2026-12-01]
- gh-475 via `/factory` (PR #476, merge `7882b0de`): Background tasks panel lists main-agent foreground shell calls (separate `ForegroundTaskRegistry` in new `tools/foreground_tasks.py`, web live session only; model's `background_task list`, cap 4 and follow-ups unchanged), Running/Finished groups, `mode` + `last_activity_at` on `BackgroundTaskModel`, expand via `hooks/useExpandableSidePanel.ts`; process/TTY layer moved to `tools/attached_process.py`. Merge-commit Tests went red (order-dependent `test_openai_request_turn_does_not_retry_insufficient_quota`): leaked `ActivityTicker` thread spinning on a patched `time.sleep`; task ended `blocked`. Fix-forward PR #477: ticker waits on a stop event, `close()` stops it. Trap: `monkeypatch.setattr("<module>.time.sleep", ...)` patches `time.sleep` process-wide, so background threads must wait on an `Event`, never `time.sleep`. 6 learn proposals in `.agents/factory/tasks/gh-475/learn.md`, not applied. [verified 2026-12-01]
- PR #477 merged (`838717da`). `master` has no required status checks: `gh pr merge --auto` merges immediately, even with checks still running; wait for checks first, then merge. Tests run 46759328102 on the merge commit passed; gh-475 set `done`. [verified 2026-12-01]
- Fixed macOS-only failure in `tests/cli/test_sessions.py::...uses_saved_session_directory`: session store lowercases directory keys and `$TMPDIR` has `/T/`, so the test now compares `casefold()`ed paths (test-only; product case-folding unchanged). Full pytest without `-x`: 2743 passed, 11 skipped; ruff, format, basedpyright clean. [verified 2026-12-01]
- `master` branch protection now requires `test` + `terminal-windows` (strict off, admins exempt, no reviews) and repo `allow_auto_merge` is on, so `gh pr merge --auto` waits for CI (supersedes the "merges immediately" note above). PR #478 set to auto-merge (merge commit). [verified 2026-12-01]
