build: checks-pass

# Build — gh-475 integration pass

Scope: final integration of groups A (backend contract), B (frontend) and C (docs), all already in the working tree (see build-a.md, build-b.md, build-c.md). This pass inspected the full diff against plan.md and task.md, found no cross-group mismatch needing an edit, and ran the full check list. No source, test or doc file was changed in this pass; only this file was written. No live model turn was run; live observations are reused from build-b.md.

## Changed files (task-scoped, for release)

Python source
- `src/pbi_agent/tools/stream_buffer.py`
- `src/pbi_agent/tools/background_tasks.py`
- `src/pbi_agent/tools/shell.py`
- `src/pbi_agent/web/session/live_sessions.py`
- `src/pbi_agent/web/session/follow_ups.py`
- `src/pbi_agent/web/api/schemas/system.py`

Python tests
- `tests/test_background_tasks.py`
- `tests/test_shell_tool.py`
- `tests/test_stream_buffer.py`
- `tests/test_web_serve.py`

Frontend
- `webapp/src/api-types.generated.ts`
- `webapp/src/components/session/BackgroundTasksPanel.tsx`
- `webapp/src/components/session/BackgroundTasksPanel.test.tsx`
- `webapp/src/components/session/SessionPage.tsx`
- `webapp/src/components/session/SessionPage.test.tsx`

Tracked bundle (`src/pbi_agent/web/static/app/`, built with Bun 1.4.4)
- modified: `index.html`
- deleted: `assets/BoardPage-C5pPUupV.js`, `assets/DashboardPage-CKB_oX87.js`, `assets/RunDetailModal-Cw5YQxqr.js`, `assets/SessionPage-Ds0spjHW.js`, `assets/SettingsPage-BY1mE9s9.js`, `assets/index-BCYmIZfQ.js`
- added: `assets/BoardPage-BAe-kxXO.js`, `assets/DashboardPage-DZNX7xjM.js`, `assets/RunDetailModal-Cwlt-L9q.js`, `assets/SessionPage-D0GRiCzt.js`, `assets/SettingsPage-CRN0HYMD.js`, `assets/index-B3FUicg5.js`

Docs
- `docs/web-ui.md`

Not task source: `TODO.md` (conductor), `.agents/factory/tasks/gh-475/` (stage files).

## What changed per group

**A — backend contract.**
- `StreamBuffer.last_append_at`.
- `BackgroundTask` gains `mode` (default `background`), `last_activity_at` (max of start, latest output, end) and `panel_summary()`. `summary()` keeps its 12 model-facing keys.
- `BackgroundTaskManager(track_foreground=False, activity_interval=1.0)` keeps foreground shell calls in a separate `_foreground` dict, with `track_foreground()`, `finish_foreground()`, `adopt(..., foreground=)` (same row on yield handoff), `find()` and `list_all()`.
- An activity ticker thread emits `on_changed` at most once per second, and only when a running task's output changed.
- Finished foreground tasks are capped at 50.
- `list()`, `get()`, `running_count()`, the capacity check, `close()` and `on_finished` are unchanged.
- `shell._run_interruptible` registers and finishes the call (`completed`, `failed`, `killed` or `timed_out`), gated on the opt-in manager, `background_handoff` and `tool_call_id`. Tracking errors are suppressed, and the payload returned to the model is unchanged.
- The web live-session manager opts in. The snapshot and `background_tasks_updated` use `list_all()`.
- The kill route sends foreground tasks to `display.request_tool_interrupt`, falling back to `manager.kill` if the task was adopted meanwhile.
- `BackgroundTaskModel` gains `mode` and `last_activity_at`, and the API types were regenerated.

**B — frontend.**
- `BackgroundTasksPanel` was rewritten:
  - Header: title, expand/restore (`aria-pressed`) and close. No summary line and no clear action.
  - Groups: collapsible "Running" (open) and "Finished" (closed), each with a count. An `Empty` state shows when there are no tasks.
  - Ordering: `groupTasks()` sorts by `last_activity_at` desc.
  - Rows: compact, with a "Background" outline badge on non-foreground rows, outcome badges for failed (with exit code), killed and timed_out, live duration on the right, and an icon-only stop button.
  - Finished shows 10 rows, then "Show more" reveals the rest.
  - Shell output expansion and sub-agent navigation are kept.
- `SessionPage` expands the side panel to 70% through `usePanelRef` and restores the stored size. The topbar dot counts only non-foreground running tasks.
- Tests were rewritten or extended, and the bundle was rebuilt.

**C — docs.**
- `docs/web-ui.md` gains a new `### Background tasks panel` section covering listing scope, the topbar dot, groups, ordering, Show more, badges, stop, expand/close and lifetime.
- `docs/tools.md` was reread; it describes only the model side and is unchanged.

## Integration review (cross-group)

| Check | Result |
| --- | --- |
| Backend schema fields vs generated TS types | `mode?: "foreground" \| "background"` and `last_activity_at: number` on `BackgroundTaskModel` / `BackgroundTaskOutputModel`. These match `schemas/system.py`, and `tests/test_api_types_codegen.py` passes in the full suite. |
| Frontend `mode` default vs schema default | The frontend treats a missing `mode` as background (`mode !== "foreground"`), matching the schema default `"background"`. |
| Stop on foreground row | The panel calls the existing kill route, and the backend dispatches it to the tool interrupt (`follow_ups._interrupt_foreground_task`). The docs say "interrupts a normal command… kills a background task". Consistent. |
| Retention / lifetime wording | Docs say 50 finished normal commands, in memory, shown again after reload. This matches `MAX_FINISHED_FOREGROUND_TASKS = 50`, the snapshot `list_all()`, and the build-b live reload observation. |
| Topbar dot | Docs say normal commands do not light it, matching the `SessionPage` filter. |
| Out of scope respected | `!` commands are excluded (needs `background_handoff` and `tool_call_id`). Sub-agent managers do not opt in. Timeline shell cards and the `background_task` tool output are untouched (tests assert this). |

No gaps or mismatches were found, so no edits were made in this pass.

## Check evidence

pytest ran with `HOME=/private/tmp/claude-501/-Users-drod--claude-spares-spare-m8WQeA/e1d5221f-6462-4f21-8efb-47d2cb7ccb33/scratchpad/home`.

```text
$ uv run ruff check .
All checks passed!

$ uv run ruff format --check .
648 files already formatted

$ uv run basedpyright
0 errors, 0 warnings, 0 notes

$ HOME=<scratch> uv run pytest
FAILED tests/cli/test_sessions.py::DefaultWebCommandTests::test_main_run_with_session_id_uses_saved_session_directory
  AssertionError: .../40000gn/t/tmp.../saved-project != .../40000gn/T/tmp.../saved-project
1 failed, 542 passed in 6.27s
  (known host issue from task.md Environment notes: /t vs /T temp-path case; unrelated to this task)

$ HOME=<scratch> uv run pytest --deselect tests/cli/test_sessions.py::DefaultWebCommandTests::test_main_run_with_session_id_uses_saved_session_directory
2740 passed, 11 skipped, 1 deselected in 50.82s
  (the flaky test_lost_manager_lease_rejects_new_live_sessions passed in this run)

$ bun run test:web
 Test Files  63 passed (63)
      Tests  963 passed (963)

$ bun run lint
$ eslint webapp/src webapp/vite.config.ts      (exit 0)

$ bun run typecheck
$ tsc -p webapp/tsconfig.json --noEmit         (exit 0)

$ bunx bun@1.4.4 run web:build                 (run 1, then run 2)
built; only the usual >500 kB chunk-size warning
git status --short after run 1 == after run 2 (cmp: identical), and the bundle file
names equal those already in the tree before this pass -> no further drift

$ bun run docs:build
✓ rendering pages...
build complete in 1.86s.
```

## Acceptance criteria (profile check `acceptance_tests`)

| AC | Proof | Result |
| --- | --- | --- |
| 1 Foreground command shows while running, moves to Finished | `tests/test_shell_tool.py::test_shell_foreground_call_is_tracked_until_it_ends`; `tests/test_web_serve.py::test_foreground_shell_task_in_panel_listing_output_and_kill` (snapshot + `background_tasks_updated`); `tests/test_background_tasks.py::test_foreground_task_is_listed_for_the_panel_only`. build-b.md live run: "Count to three then fail" showed under Running, then under Finished. | pass |
| 2 Background vs normal distinguishable on the row | `BackgroundTasksPanel.test.tsx` "marks background rows and leaves foreground rows unmarked". Live, dark and light: the Background badge appeared only on the `run_in_background` row (build-b.md). | pass |
| 3 Running expanded / Finished collapsed with counts, toggles; Finished membership | `BackgroundTasksPanel.test.tsx` "opens Running and collapses Finished with counts, and toggles both"; `it.each(["completed","failed","killed","timed_out"])` groupTasks Finished membership. Live "Running 2", then "Running 1 / Finished 1". | pass |
| 4 Outcome marker with exit code; none on success | `BackgroundTasksPanel.test.tsx` "shows outcome badges with exit codes and no badge for a success"; `test_shell_tool.py::test_shell_foreground_call_is_tracked_until_it_ends` (failed + exit code), `..._interrupted_is_tracked_as_killed`, `..._refused_handoff_is_timed_out`. Live "Failed · exit 2". | pass |
| 5 Newest first by last activity; output moves to top | `test_background_tasks.py::test_last_activity_follows_output`, `::test_activity_ticker_reports_output_only`, `::test_activity_ticker_stops_when_nothing_runs`; `test_stream_buffer.py::test_stream_buffer_records_last_append_time`; panel tests "splits by status and orders by last activity, then start, then id", "moves a running task to the top when its activity is newer", "orders finished tasks with the most recently ended first". | pass (unit; output-driven reorder not exercised live) |
| 6 Show more for many finished | `BackgroundTasksPanel.test.tsx` "pages finished tasks behind Show more" (12 → 10 → 12). | pass (unit only) |
| 7 Expand + close, no clear; expand reversible | Panel test "has expand and close header actions and no clear action"; `SessionPage.test.tsx` "expands and restores the background tasks panel without remounting the chat". Live widths 487.5 → 682.5 → 487.5 px (build-b.md). | pass |
| 8 Compact rows: title left, duration right, icon-only stop | Panel tests "renders compact rows: title, duration and an icon-only stop on running tasks", "shows no stop control on finished rows". The live view was compared with the issue screenshot (build-b.md). | pass |
| 9 Existing abilities still work | Panel tests "expands a shell row to show its command and output", "labels background sub-agents by intent and navigates to their session", "shows stored output for sub-agents that failed before getting an agent id", "ticks the elapsed time of running tasks", "shows an empty state without tasks", plus stop → `onKill` in the compact-rows test. `test_web_serve.py::test_foreground_shell_task_in_panel_listing_output_and_kill` covers the output and kill routes. `test_background_tasks.py::test_output_returns_live_foreground_output`. | pass (stop from the panel not clicked live, to avoid a paid follow-up turn) |
| 10 Existing primitives, semantic tokens, light + dark | `bun run lint` exit 0 (includes `shadcn/no-restyle` and the no-raw-colors rules). Live light and dark check recorded in build-b.md. | pass |
| 11 Docs reflect behaviour; checks pass | `docs/web-ui.md` `### Background tasks panel`; `bun run docs:build` passes; all checks above pass (except the known host failure). | pass |

Agent-side invariants are each covered by a test:
- `test_summary_keeps_its_model_facing_keys`
- `test_foreground_tasks_do_not_use_background_capacity`
- `test_finish_foreground_sets_outcome_without_on_finished`
- `test_adopt_foreground_keeps_task_and_reports_once`
- `test_shell_foreground_tracking_does_not_change_the_payload`
- `test_shell_foreground_tracking_errors_are_ignored`
- the web test asserting that no `background_result` follow-up is queued for a foreground task

## Docs check (profile check `docs`)
- `docs/web-ui.md` now has `### Background tasks panel`, which describes the new behaviour (group C).
- `bun run docs:build` passes.
- `docs/tools.md` is unchanged because it describes only the model side.
- No contradictions are left: the older panel mentions are in historical changelog files only (build-c.md).

## Assumptions (provisional)
- I assumed integration needed no code edits because every cross-group item in the table above was consistent. If reviewers want the stop icon at `icon-sm` (the plan) instead of `icon-xs` (build B), it is a one-word change and needs a bundle rebuild.
- I reused build-b.md's live observations as allowed. Show more, output-driven reordering and stopping from the panel are covered by unit tests only.

## Remaining risk / follow-ups
- Shell interrupt race (build-a.md): a Stop clicked in the instant before a yield handoff may need a second click.
- Event volume: up to one full-list event per second while output flows. If lag shows up, truncate `command` in `panel_summary()`.
- Think-ahead for verify: to exercise Show more and reordering cheaply, run one turn with about 12 quick `echo` calls plus a `for i in 1 2 3 4 5; do echo $i; sleep 1; done` command.

## Unrelated dirty files / pre-existing failures
- `TODO.md` (conductor) and the stage files under `.agents/factory/tasks/gh-475/`.
- Pre-existing host failure: `tests/cli/test_sessions.py::DefaultWebCommandTests::test_main_run_with_session_id_uses_saved_session_directory` (temp-path case), unrelated to this task.
