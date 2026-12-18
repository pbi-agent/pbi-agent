build: checks-pass

## gh-488 — Web Interactive mode default

- `webapp/src/components/session/SessionPage.tsx`: only missing `pbi-agent.interactive-mode` now falls back to `"true"`. Existing values retain the exact comparison. A stored false from an earlier automatic write is indistinguishable from a deliberate opt-out and stays off. No migration, control, presentation, persistence or send-path changes.
- `webapp/src/components/session/SessionPage.test.tsx`: added first-turn cases, updated existing continuation and toggle coverage.
- `docs/tools.md`: documented the default, remembered choice, click and Shift+Tab opt-out, retaining tool restrictions. Searched README, docs, packaged guides and web UI for Interactive mode and `ask_user`. No contradictions left. Existing labels and tooltips already describe the current state and action.
- `src/pbi_agent/web/static/app/`: rebuilt index.html and replaced six hashed JS chunks (BoardPage, DashboardPage, RunDetailModal, SessionPage, SettingsPage, index). Compared against HEAD after substituting new chunk names: only the SessionPage initializer differs, by the expected 10 characters. Risk remains normal despite 16 raw paths including deletes and replacements; seven logical generated files and three handwritten files. Include new chunks along with old chunk deletions when staging later.

## Acceptance results

| Check | Result |
| --- | --- |
| Fresh browser | Pass. Before interaction, Disable interactive mode, pressed true, composer true. New-session expanded send true; saved-session expanded and slash sends true. |
| Saved off | Pass. Seeded false restores Enable interactive mode, unpressed, composer false. First expanded and continuing slash sends false. |
| Persistence | Pass. Explicit true restores on. Click off and Shift+Tab on update storage and survive unmount/remount. Both tooltips and ignored shortcut variants covered. Browser reloads corroborated both states. |
| Compatibility | Pass by request assertions and inspection. Empty creation omits the flag. The first message is the first tool-bearing turn; the existing runtime uses its flag for `ask_user` (`agent/session/runtime.py:583,690,871`). Omitted `interactive_mode` remains False (`web/api/schemas/system.py:408`). No CLI, Python, tool gating, API or type changes. |

## Validation

`sh /tmp/gh488-check worker` exited 0 twice, including after adding the fresh slash assertion. Cached Bun 1.4.4 confirmed. Final results:

- `bun run test:web` — 63 files, 971 tests passed (26.09s). Non-failing React act warnings.
- `bun run lint` and `bun run typecheck` — passed.
- `bun run web:build` — passed (496ms); Vite warned about minified chunks over 500 kB.
- `bun run docs:build` — passed (2.14s).
- `uv run ruff format --check .` — 662 files already formatted.
- `git diff --check -- docs webapp src` — clean. Final wrapper output in `/tmp/gh488-worker.out`, per-command Bun logs `/tmp/gh488-worker-*`.

## Verify scratch browser

After pinned build, backed up the read-only real SQLite DB to `/tmp/gh488.axtMDN/sessions.db`, cleared leases only in that copy, used empty fixture `/tmp/gh488.axtMDN/ws`. Started `PBI_AGENT_SESSION_DB_PATH="$S/sessions.db" BROWSER=true uv run --no-sync --directory "$S/ws" --project "$PWD" pbi-agent web --port 7488 --no-open` (uv PID 38790). Bootstrap HTTP 200 after startup retry.

Retained `/tmp/gh488-smoke.cjs` for reuse: start a fresh verify scratch server and run `bun /tmp/gh488-smoke.cjs 7488` (port argument optional; local cached Playwright Core 1.65.1 and headless Chromium). Exit 0. Two isolated `/sessions` contexts:

1. Fresh pressed/stored true. Theme reloads stayed true. Creation omitted `interactive_mode`; first message true.
2. Fresh true → click false → reload false → Shift+Tab true → reload true → click false → reload false. Creation omitted the flag; first message false.

Both message POSTs intercepted and aborted before provider execution. No live model calls; verified tool availability through payloads and runtime inspection, not model behavior. Dark, light and reset system themes had identical clientWidth/scrollWidth: button 36/36, control ancestors 76/76 and 243/243, main section 1000/1000, document 1280/1280. Same-origin 800px iframe: 36/36, 76/76, 243/243, section 520/520, document 800/800. All ancestors matched; no horizontal scroller to exercise. Browser closed, PID stopped, lsof and pgrep confirmed no listener or process; scratch removed.

## Handoff

Initial status showed unrelated modified `TODO.md` and untracked task directory. Preserved both except for this requested build report. No Git index or history operations. No blockers. For verification use a clean browser context rather than an existing origin with a saved false.
