build: checks-pass

# Build A — gh-475 backend contract (Python)

Scope: plan.md "Group A — backend contract (Python)" only. No frontend panel, SessionPage or docs edits (groups B and C).

Pre-existing dirty files at start (not touched by this group): `TODO.md` (conductor), `.agents/factory/tasks/gh-475/` (stage files).

## Changed files

- `src/pbi_agent/tools/stream_buffer.py`: new `last_append_at` property (`time.time()` of the latest non-empty append, `None` before any).
- `src/pbi_agent/tools/background_tasks.py`
  - `BackgroundTaskMode = Literal["foreground", "background"]`; constants `ACTIVITY_NOTIFY_INTERVAL_SECONDS = 1.0`, `MAX_FINISHED_FOREGROUND_TASKS = 50`.
  - `BackgroundTask`: field `mode = "background"`; properties `last_output_at` (latest buffer append, either stream) and `last_activity_at` (max of start, last output, end); `panel_summary()` = `summary()` + `mode` + `last_activity_at`. `summary()` keeps its exact 12 keys.
  - `BackgroundTaskManager(track_foreground=False, activity_interval=...)`, with a separate `_foreground` dict.
  - `track_foreground(attached, *, display_command, intent, working_directory, compression, tool_call_id)`: returns `None` unless opted in and open. No capacity check, no watch thread. Notifies changed and starts the ticker.
  - `finish_foreground(task, *, status)`: a no-op unless the task is still in `_foreground` and running. Sets `ended_at`, `exit_code` (process `poll()`, or `None` for `timed_out`) and `status`, prunes finished foreground tasks above 50 (oldest `ended_at` first), and notifies changed. Never calls `on_finished`.
  - `adopt(..., foreground=None)`: after `_check_capacity`, moves the same object from `_foreground` into `_tasks` and sets `mode="background"`, `timeout_ms` and `compression`. `task_id` and `started_at` are kept. On a capacity or closed error the task stays in `_foreground`.
  - `find()` and `list_all()` (both dicts, `panel_summary()`, sorted by `started_at`). `output()` now uses `find()` and `panel_summary()`.
  - Activity ticker: one lazy daemon thread per manager, started only when `on_changed` is set. It polls `last_output_at` of running tasks every `activity_interval`, calls `_notify_changed()` only when some running task's output time changed, and exits (under the lock) when nothing runs or the manager is closed.
  - `_register` split into `_new_task` + store. `list()`, `get()`, `running_count()`, `_check_capacity`, `close()` (still only `_tasks`) and `on_finished` are unchanged.
- `src/pbi_agent/tools/shell.py` (`_run_interruptible` / `_yield_or_kill` only)
  - `_track_foreground()` registers after spawn only when `context.background_handoff` is true, `context.tool_call_id` is set and the manager exposes `track_foreground` (it returns `None` unless the manager opted in). Errors are swallowed.
  - `try/finally` → `_finish_foreground()` with `final_status`: `completed`/`failed` by return code, `killed` on interrupt, `timed_out` after `_yield_or_kill` (a no-op once adopted), `failed` on exceptions. Errors are suppressed.
  - `_yield_or_kill(..., foreground=)` passes `foreground=` to `adopt` only when a task is tracked, so manager fakes without the kwarg keep working.
  - The payload returned to the model is unchanged (a test asserts equality with and without tracking).
- `src/pbi_agent/web/session/live_sessions.py`: the live-session manager uses `track_foreground=True`; the snapshot uses `list_all()`.
- `src/pbi_agent/web/session/follow_ups.py`: `background_tasks_updated` uses `list_all()`. `kill_saved_session_background_task` uses `find()`, so an unknown id still raises KeyError (404). For a foreground task it calls the new `_interrupt_foreground_task`, which calls `display.request_tool_interrupt(tool_call_id)`. If that raises because the call ended or moved to the background, it re-raises only if the task is still a running foreground task. If the task is now in `_tasks` (adopted), it falls back to `manager.kill`. Background tasks are killed as before.
- `src/pbi_agent/web/api/schemas/system.py`: `BackgroundTaskModel` gains `mode: Literal["foreground","background"] = "background"` and `last_activity_at: float`. `BackgroundTaskOutputModel` inherits both. `schemas/events.py` reuses `BackgroundTaskModel`, so it needed no edit.
- `webapp/src/api-types.generated.ts`: regenerated with `bun run web:api-types`. The only diff is the two fields on `BackgroundTaskModel` and `BackgroundTaskOutputModel`.
- Tests:
  - `tests/test_background_tasks.py` (+16 tests): panel-only listing; absent from `list()`/`get()`/`running_count()`/`background_task list|status|kill`; exact `summary()` keys; no capacity use (4 foreground + 4 background); `finish_foreground` outcome, change event, no `on_finished`, idempotent; `timed_out` has no exit code; adopt keeps id/start, flips mode, `on_finished` exactly once; adopt at cap leaves the task in foreground; `last_activity_at` follows output then end; live `output()`; ticker fires on output and stays silent without it (bounded count); ticker stops; prune; opt-out and closed managers return `None`; `close()` leaves foreground processes alone.
  - `tests/test_shell_tool.py` (+11 tests): tracked while running → `completed`/`failed` with exit code; interrupt → `killed`; yield → same row id equals payload `task_id`, `mode="background"`; refused handoff → `timed_out`, no exit code; no tracking without opt-in or with `background_handoff=False`; payload equal with and without tracking (3 commands); tracking errors ignored.
  - `tests/test_stream_buffer.py` (+1): `last_append_at`.
  - `tests/test_web_serve.py` (+1, plus `import sys`): snapshot and `background_tasks_updated` carry `mode`/`last_activity_at` for a foreground and a background task; the output route returns a running foreground task's live stdout; the kill route on a foreground task calls the tool interrupt and not `manager.kill`; finishing a foreground task queues no `background_result` follow-up.

## Check evidence

All pytest runs used `HOME=/private/tmp/claude-501/-Users-drod--claude-spares-spare-m8WQeA/e1d5221f-6462-4f21-8efb-47d2cb7ccb33/scratchpad/home`.

```text
$ uv run ruff check .
All checks passed!

$ uv run ruff format --check .
645 files already formatted

$ uv run basedpyright
0 errors, 0 warnings, 0 notes

$ bun run web:api-types
$ uv run python3 scripts/generate_api_types.py   (diff: 2 lines, the two model types)

$ HOME=<scratch> uv run pytest tests/test_background_tasks.py tests/test_shell_tool.py tests/test_session_background.py tests/test_web_serve.py tests/test_api_types_codegen.py tests/test_stream_buffer.py tests/test_sub_agent_tool.py tests/test_tool_registry.py
437 passed in 25.10s

$ HOME=<scratch> uv run pytest -p no:randomly
FAILED tests/cli/test_sessions.py::DefaultWebCommandTests::test_main_run_with_session_id_uses_saved_session_directory
  (known host issue from task.md: /T vs /t temp-path case; unrelated)
1 failed, 542 passed in 6.23s

$ HOME=<scratch> uv run pytest --deselect tests/cli/test_sessions.py::DefaultWebCommandTests::test_main_run_with_session_id_uses_saved_session_directory
2740 passed, 11 skipped, 1 deselected in 50.36s
```

`ruff format` reformatted 3 of my files (test_web_serve.py, background_tasks.py and one other) before the `--check` run above.

## Expected cross-group effect (for group B)

`bun run typecheck` now fails until group B updates its fixtures. This is expected: `last_activity_at` is required in the generated type.

```text
webapp/src/components/session/BackgroundTasksPanel.test.tsx(21,76): error TS2322: ... Types of property 'last_activity_at' are incompatible. Type 'number | undefined' is not assignable to type 'number'.
```

Group B's fixtures must add `last_activity_at` (and `mode` where relevant), as plan.md already says.

## Assumptions (provisional)

- `list_all()` returns tasks sorted by `started_at` (oldest first). The panel sorts by `last_activity_at` itself, so server order only affects stability.
- Ticker semantics: the first tick that sees a running task with any output fires once, even if that output came before the start event. That gives at most one redundant event per task and keeps the code simple.
- For `killed`/`failed` foreground rows, `exit_code` is the process `poll()` value (e.g. `-9` after a kill), mirroring `_watch` for background tasks. The model still sees exit 130.
- The kill route raises 400 (via the existing `bad_request`) only if the interrupt is refused while the task is still a running foreground task. Races with the call ending or moving to the background are absorbed silently or fall back to `manager.kill`.
- `close()` also stops the ticker. Running foreground processes are left to the shell call that owns them, which already kills them on session end or interrupt.

## Remaining risk and follow-ups

- Small race: an interrupt requested in the instant before a yield handoff, after the shell loop's last interrupt check, is not seen. The post-call `mode == "background"` check covers it only when the adoption finished first. The impact is that a single Stop click may need repeating.
- Event volume: up to 1 full-list event per second while any task produces output (bounded by the 50 finished-foreground cap). As planned, truncating `command` in `panel_summary()` is the follow-up if `verify` shows lag.
- Think-ahead: a test-only `activity_interval` already exists on the manager. For live verification, a command like `for i in 1 2 3 4 5; do echo $i; sleep 1; done` shows reordering on output.

Candidate memory note: "BackgroundTaskManager keeps foreground shell calls in a separate `_foreground` dict (web live-session only, `track_foreground=True`). The agent-facing `list/get/summary/running_count/cap/on_finished` never see them; the UI uses `list_all()`/`find()`/`panel_summary()`. [verified 2026-12-01]"
