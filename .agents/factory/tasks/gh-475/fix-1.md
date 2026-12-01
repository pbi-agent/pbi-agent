fix: done

# Fix 1 — gh-475 (quality-1.md findings)

## Findings fixed

1. **Extract foreground tracking out of BackgroundTaskManager into a typed module (blocker).**
   - Added `src/pbi_agent/tools/foreground_tasks.py`, which has two parts:
     - `ForegroundTaskRegistry` is a thread-safe store with `add`, `get`, `tasks`, `running`, `take` (atomic removal on adopt), `finish` (sets the outcome and prunes) and `_prune`. It also holds `MAX_FINISHED_FOREGROUND_TASKS`.
     - `ActivityTicker` is a single daemon thread with `ensure()` and `running`. It checks and stops atomically under its own lock, so `ensure()` cannot miss a new task. It also holds `ACTIVITY_NOTIFY_INTERVAL_SECONDS`.
   - `BackgroundTaskManager` now composes both:
     - `self._foreground = ForegroundTaskRegistry()`.
     - `self._ticker = ActivityTicker(...)`, created only when `on_changed` is set, which matches the old early return.
     - `_running_tasks()` returns `[]` once the manager is closed, which matches the old closed check.
     - `adopt`, `track_foreground`, `finish_foreground`, `find` and `list_all` delegate to these parts.
   - Lock order is ticker, then manager, then registry. `ensure()` is only called outside the manager lock.
   - `background_tasks.py` drops from 1061 to 1021 lines.
   - `shell.py`:
     - `_background_manager()` is now typed `BackgroundTaskManager | None`.
     - `_track_foreground` and `_finish_foreground` call `track_foreground()` and `finish_foreground()` directly.
     - The `getattr`, `callable` and `isinstance` probes are removed.
     - `_yield_or_kill` passes `foreground=foreground` to `adopt()` directly; the conditional `**extra` is removed.
     - Tracking errors are still suppressed, so the payload returned to the model is unchanged.
2. **Move side-panel expand state into a dedicated hook (major).**
   - Added `webapp/src/hooks/useExpandableSidePanel.ts`: a generic `useExpandableSidePanel<T>(visiblePanel)` that returns `{ panelRef, expanded, toggle }`.
   - The hook owns the stored restore size, the reset when the panel changes (the same render-phase update as before), the resize effect and the 70% expanded size.
   - `SessionPage.tsx` now only calls `useExpandableSidePanel<SidePanel>(sidePanelVisible ? sidePanel : null)` and wires `panelRef`, `expanded` and `toggle`.
   - The `usePanelRef` import and the `EXPANDED_SIDE_PANEL_SIZE` constant moved out of `SessionPage.tsx`.

Behaviour is unchanged: the model-visible shell payload, the background cap, follow-ups, the model's `background_task list`, the panel listing and the expand/restore behaviour.

## Files changed (this fix)
- `src/pbi_agent/tools/foreground_tasks.py` (new)
- `src/pbi_agent/tools/background_tasks.py`
- `src/pbi_agent/tools/shell.py`
- `tests/test_background_tasks.py`: refactor-only test changes:
  - the ticker assertion now reads `manager._ticker.running`;
  - the prune test now monkeypatches `foreground_tasks.MAX_FINISHED_FOREGROUND_TASKS`.
- `webapp/src/hooks/useExpandableSidePanel.ts` (new)
- `webapp/src/components/session/SessionPage.tsx`
- Tracked bundle `src/pbi_agent/web/static/app/` (rebuilt with Bun 1.4.4):
  - modified: `index.html`
  - new assets (these replace the build-stage assets `*-BAe-kxXO`, `*-DZNX7xjM`, `*-Cwlt-L9q`, `*-D0GRiCzt`, `*-CRN0HYMD` and `index-B3FUicg5`, which are now gone):
    - `assets/BoardPage-Csz9ggqo.js`
    - `assets/DashboardPage-TFHhvtIA.js`
    - `assets/RunDetailModal-D5tLw3ab.js`
    - `assets/SessionPage-Zw5TpcVe.js`
    - `assets/SettingsPage-uJ4BH01r.js`
    - `assets/index-BLexf6MI.js`
  - still deleted compared with `master`: `BoardPage-C5pPUupV.js`, `DashboardPage-CKB_oX87.js`, `RunDetailModal-Cw5YQxqr.js`, `SessionPage-Ds0spjHW.js`, `SettingsPage-BY1mE9s9.js`, `index-BCYmIZfQ.js`

## Validation

pytest ran with `HOME=/private/tmp/claude-501/-Users-drod--claude-spares-spare-m8WQeA/e1d5221f-6462-4f21-8efb-47d2cb7ccb33/scratchpad/home`.

```text
$ uv run ruff check .
All checks passed!
$ uv run ruff format --check .
652 files already formatted
$ uv run basedpyright
0 errors, 0 warnings, 0 notes
$ HOME=<scratch> uv run pytest tests/test_background_tasks.py tests/test_shell_tool.py tests/test_stream_buffer.py tests/test_web_serve.py tests/test_sub_agent_tool.py tests/test_session_background.py
409 passed in 25.29s
$ HOME=<scratch> uv run pytest --deselect tests/cli/test_sessions.py::DefaultWebCommandTests::test_main_run_with_session_id_uses_saved_session_directory
2740 passed, 11 skipped, 1 deselected in 51.54s
  (deselected: known host temp-path case failure, see task.md Environment notes)
$ bun run test:web
 Test Files  63 passed (63)
      Tests  963 passed (963)
$ bun run lint
$ eslint webapp/src webapp/vite.config.ts      (exit 0)
$ bun run typecheck
$ tsc -p webapp/tsconfig.json --noEmit         (exit 0)
$ bunx bun@1.4.4 run web:build                 (run twice)
built; only the usual >500 kB chunk-size warning; second run produced the same asset names (no drift)
```

No live browser run: the expand/restore path is covered by `SessionPage.test.tsx` ("expands and restores the background tasks panel without remounting the chat"), and the hook moves the logic without changing it.

## Remaining risk
- The ticker now takes its own lock and then the manager lock, where before it used only the manager lock. Nothing takes these locks in the reverse order (`_ensure_ticker` is never called while the manager lock is held), so there is no deadlock path.
