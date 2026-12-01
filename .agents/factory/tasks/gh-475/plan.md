# Plan: gh-475 — redesign and group tasks in the Background tasks panel

plan: ready

## Summary
The panel reads the live session's `BackgroundTaskManager` through the snapshot and `background_tasks_updated` events. Foreground shell calls never enter that manager, and no task carries a last-output time.

The plan adds a **separate foreground registry inside the manager**, fed by the shell tool's interruptible path and enabled only for the web live-session manager. Everything the agent uses (`list()`, `get()`, `running_count()`, `summary()`, capacity check, `on_finished`) keeps reading the existing `_tasks` dict only, so the model's view, the cap and result follow-ups do not change. The web layer reads a new combined listing with two extra fields (`mode`, `last_activity_at`). The panel is then rewritten around two collapsible groups with compact rows.

Three ordered build groups: A backend contract, B frontend, C docs. Estimated 14-18 source, test and doc files plus the rebuilt bundle. Risk stays `high` (shell tool path, web API contract, diff size). Profile stays `build`.

## Decisions
| Open question | Decision | Reason |
| --- | --- | --- |
| How foreground calls reach the panel | `BackgroundTaskManager` gets a second dict `_foreground` and an opt-in constructor flag `track_foreground: bool = False`. Only `live_sessions.py` passes `True`. `shell._run_interruptible` registers the spawned process when the manager opts in, `context.background_handoff` is true and `context.tool_call_id` is set. | Output and last-output time need the `AttachedProcess` buffers, which only the shell tool holds. A separate dict leaves cap, `list()`, `get()`, `running_count()`, `close()` and `on_finished` untouched. The opt-in keeps CLI `run` and sub-agent managers (`own=True`) from retaining buffers; the two context gates exclude user `!` commands. |
| Model-facing output | `BackgroundTask.summary()` keeps its exact 12 keys. New `panel_summary()` = `summary()` + `mode` + `last_activity_at`, used only by the web listing and output route. | `background_task list/status/kill` render `summary()` as `key: value` text to the model; new keys there would change what the agent sees. |
| Row identity on `yield_time_ms` handoff | One row. `adopt(..., foreground=task)` moves the same `BackgroundTask` object from `_foreground` into `_tasks` and sets `mode="background"`; `task_id` and `started_at` are kept. | No duplicate row, expanded state survives. Foreground tasks get the usual `bg-<8 hex>` id at registration, so the id the model receives on handoff has the same format as today. |
| Last activity | `StreamBuffer` records `last_append_at` (`time.time()`) on each non-empty append. `last_activity_at = max(started_at, stdout/stderr last_append_at, ended_at)`. Sub-agent tasks therefore move only on start and end (their buffers are written at the end). | Smallest change that satisfies "latest of start, latest output, end". Sub-agent internals are out of scope. |
| Output-driven events | One lazy daemon thread per manager, started when a task starts running and `on_changed` is set, ticking every `ACTIVITY_NOTIFY_INTERVAL_SECONDS = 1.0` (constructor override for tests). It calls `_notify_changed()` only when the `(task_id, last_activity_at)` set of running tasks changed since its last tick, and exits when nothing runs. | At most one extra event per second, none when output is quiet, none in CLI managers (`on_changed` is `None`). Touches only the UI callback. |
| Stop for a foreground row | The panel keeps calling the existing kill route. `kill_saved_session_background_task` looks the task up in the combined view: `mode == "foreground"` → `display.request_tool_interrupt(tool_call_id)`; if that raises because the call is no longer active and the task is now in `_tasks`, fall back to `manager.kill`; otherwise as today. | One client call, no race with handoff, and the model gets the normal `interrupted` payload through the existing path. No new route. |
| Foreground final status | `completed` (exit 0), `failed` (non-zero or exception), `killed` (interrupted), `timed_out` (killed at yield because handoff was unavailable or refused). `exit_code` = process return code, `None` for `timed_out`. | Mirrors `_watch`. |
| Output of a running foreground task | `manager.output(task_id)` resolves in both dicts and reads the live buffers. | The registered task shares the process's `StreamBuffer`s, so the existing route and the panel's 1 s refresh work unchanged. |
| Retention | Finished foreground tasks are capped at `MAX_FINISHED_FOREGROUND_TASKS = 50`, oldest `ended_at` evicted. In memory only, same lifetime as background tasks. | Bounds memory and the full-list event payload. Matches the issue's persistence assumption; no session DB change. |
| Expand | `SessionPage` owns `sidePanelExpanded`. Toggle on: store the side panel's current size and call `resize("70%")` through a `usePanelRef` handle on the `session-files` panel (chat keeps its 30% minimum). Toggle off: restore the stored size. Reset when the side panel closes or changes. | The issue allows "wider or full". Collapsing or hiding the chat risks scroll and composer state; no remount and no overlay z-index is needed this way. |
| Background vs normal marker | Background-mode rows (shell and sub-agent) carry `Badge variant="outline" size="meta"` with text "Background". Foreground rows carry none. | Readable without expanding, existing primitive, theme tokens only. |
| Topbar running dot | Counts running tasks with `mode === "background"` only. | Keeps today's meaning; otherwise the dot flashes on every shell call. |
| Copy | Title stays "Background tasks". Empty state: "No tasks yet" / "Shell commands the agent runs and background sub-agents appear here." | The issue keeps the panel name. |
| Finished page size | 10 rows, "Show more" reveals all remaining. | Issue assumption. |

## Scope guard
Not changed: `summary()` keys, `list()`, `get()`, `running_count()`, `_check_capacity`, `close()` semantics for `_tasks`, `on_finished` wiring, `render_background_result`, `background_task` tool, timeline shell cards, user `!` path, sub-agent managers, session DB, routes (paths and response models keep their names), dependencies.

## Group A — backend contract (Python)

Manager and buffer (`src/pbi_agent/tools/background_tasks.py`, `stream_buffer.py`):
- `StreamBuffer.last_append_at: float | None` property.
- `BackgroundTask`: field `mode: Literal["foreground", "background"] = "background"`, property `last_activity_at`, method `panel_summary()`.
- `BackgroundTaskManager(track_foreground=False, activity_interval=ACTIVITY_NOTIFY_INTERVAL_SECONDS)`.
- `track_foreground(attached, *, display_command, intent, working_directory, compression, tool_call_id) -> BackgroundTask | None`: returns `None` when not opted in or closed; never checks capacity; no watch thread; notifies changed.
- `finish_foreground(task, *, status)`: no-op unless the task is still in `_foreground` and running; sets `ended_at`, `exit_code`, `status`; prunes; notifies changed; never calls `on_finished`.
- `adopt(..., foreground: BackgroundTask | None = None)`: after the capacity check, reuse the given object (set `mode`, `timeout_ms`, cursors, move dicts). On a capacity error the task stays in `_foreground`.
- `list_all()` (both dicts, `panel_summary()`), `find(task_id)` (both dicts). `output()` uses `find` and `panel_summary()`.
- Activity ticker as decided above. `close()` leaves `_foreground` processes to the shell call that owns them.

Shell tool (`src/pbi_agent/tools/shell.py`, `_run_interruptible` / `_yield_or_kill` only):
- Register after spawn under the three gates. Finish on every exit path: normal return, interrupt, kill at yield, exception (`try/finally` that finishes a still-running foreground task as `failed`). Pass `foreground=` to `adopt`.
- Tracking errors are suppressed; the dict returned to the model is byte-identical with and without tracking.

Web layer:
- `live_sessions.py`: construct the manager with `track_foreground=True`; snapshot uses `list_all()`.
- `follow_ups.py`: `_publish_background_tasks_updated` uses `list_all()`; kill dispatch as decided.
- `schemas/system.py` `BackgroundTaskModel`: `mode: Literal["foreground", "background"] = "background"`, `last_activity_at: float`. `BackgroundTaskOutputModel` inherits both. Check `schemas/events.py:130-136` reuses the model; add the fields there if it declares its own.
- Regenerate `webapp/src/api-types.generated.ts` with `bun run web:api-types` (belongs to this group so `tests/test_api_types_codegen.py` passes).

Tests (pytest style, parametrize where shapes repeat):
- `tests/test_background_tasks.py`: foreground task is in `list_all()` with `mode="foreground"` and absent from `list()`, `get()`, `running_count()`; `summary()` key set equals the current 12 keys exactly; four running foreground tasks do not block four background starts; `finish_foreground` sets status/exit/end, fires `on_changed`, never `on_finished`; `adopt(foreground=)` keeps `task_id`, flips mode, appears in `list()`, fires `on_finished` exactly once at exit; adopt at the cap raises and leaves the task in foreground; `last_activity_at` rises after output and equals `ended_at` after finish; ticker fires `on_changed` after new output and stays silent without output (bounded call count, small interval); pruning above 50; `output()` returns live stdout for a foreground task; opt-out and closed managers return `None`; `background_task` tool `list` omits a foreground task and `status`/`kill` on its id report an unknown task.
- `tests/test_shell_tool.py`: with an opted-in manager, a foreground call is listed as running during execution (captured from `on_changed`) and ends `completed`; non-zero exit → `failed` with exit code; interrupt → `killed`; yield → same id, `mode="background"`, payload `task_id` equal to the row id; refused handoff → `timed_out`; `background_handoff=False` and a default manager track nothing; returned payload equals the untracked payload.
- `tests/test_web_serve.py`: snapshot and `background_tasks_updated` carry `mode` and `last_activity_at` for a foreground and a background task; output route returns a foreground task; kill route on a running foreground task calls `request_tool_interrupt` and does not call `manager.kill`; finishing a foreground task queues no `background_result` follow-up.
- `tests/test_stream_buffer*.py` if present, else in `test_background_tasks.py`: `last_append_at` is `None` before and set after append.

## Group B — frontend

`BackgroundTasksPanel.tsx` (rewrite; props gain `expanded?: boolean`, `onToggleExpand?: () => void`):
- Header: title, then expand button (`Maximize2Icon` / `Minimize2Icon`, labels "Expand background tasks panel" / "Restore background tasks panel size", `aria-pressed`) and close. No summary line, no trash.
- Exported pure helper `groupTasks(tasks)` → `{ running, finished }`, each sorted by `last_activity_at` desc, then `started_at` desc, then `task_id`.
- Two `Collapsible` groups with trigger buttons "Running" / "Finished", count beside the label, chevron. Running open and Finished closed by default; a group with zero tasks is not rendered; `Empty` when there are no tasks at all.
- Row, one line: leading `ChevronRightIcon` (shell, toggles output) or `BotIcon` (sub-agent with id, navigates; trailing `ChevronRightIcon`); title = intent, else command in mono, truncated with `title` attribute; "Background" badge when `mode === "background"`; outcome badge only for `failed` ("Failed · exit N" when `exit_code` is a number), `killed`, `timed_out`, using the existing `STATUS_VARIANT`; duration right in `text-xs text-muted-foreground tabular-nums`; on running rows an icon-only `Button variant="ghost" size="icon-sm"` with `SquareIcon`, `aria-label="Stop <title>"`.
- Rows are flat (no per-row card border), hover uses a semantic token (`hover:bg-accent`). No raw colors, no `dark:` overrides, no `space-*`.
- Expanded shell content unchanged in substance (Input, Output, stderr, error, loading) plus the task id line; the 1 s refresh effect stays.
- Finished: `FINISHED_PAGE_SIZE = 10`; a `Button variant="link" size="sm"` "Show more" appears when more exist and reveals all.
- Keep `formatElapsed` and live elapsed via `useNow`.

`SessionPage.tsx`: `usePanelRef` on the `session-files` panel, `sidePanelExpanded` state and toggle as decided, passed to the panel; reset in the existing side-panel change paths; topbar count filters on `mode === "background"`.

Types: `webapp/src/types.ts` needs no edit if it re-exports the generated model; confirm `BackgroundTask` exposes the two fields. `api.ts`, `store.ts`, `events.ts` stay as they are.

Tests:
- `BackgroundTasksPanel.test.tsx` (rewrite): empty state copy; Running open and Finished closed with correct counts, both toggle; Finished holds completed, failed, killed, timed_out; foreground vs background row (badge present only on background); outcome badges and exit code, none on completed; ordering inside each group by `last_activity_at`, and a rerender with a newer `last_activity_at` moves a running row to the top; 12 finished tasks show 10 then all after "Show more"; header has expand and close and no button matching /clear|trash|delete/i; expand button calls `onToggleExpand` and reflects `expanded`; stop button calls `onKill` with the task id and is icon-only with an accessible name; shell row expands to command and output (mocked `getBackgroundTaskOutput`); sub-agent row navigates; live elapsed with fake timers; `formatElapsed`; `groupTasks` unit cases.
- `SessionPage.test.tsx`: expand then restore keeps the same composer node (no remount) and flips the button state; topbar dot ignores a running foreground task; the existing toggle test still passes.
- Test fixtures building `BackgroundTask` objects gain `mode` and `last_activity_at`.

Bundle: `bunx bun@1.4.4 run web:build` (local Bun is 1.4.5; CI pins 1.4.4), commit-ready `src/pbi_agent/web/static/app/**`; run it twice and confirm `git status` is identical.

## Group C — docs
- `docs/web-ui.md`: new `### Background tasks panel` under `## Sessions`: what is listed (every shell command the main agent runs, background shell tasks, background sub-agents; not `!` commands, not shell calls inside sub-agents), the Background badge, Running and Finished groups with counts, ordering by last activity, outcome badges, Show more, expand and close, stop, output and sub-agent navigation, live-session-only lifetime.
- `docs/tools.md:126-132` describes the model's side and stays true; reread and leave unchanged unless a sentence contradicts the new panel.
- No changelog edit (release-owned). No Python fence in the new text.

## Acceptance mapping
| AC | Proof |
| --- | --- |
| 1 | `test_shell_tool.py` running-then-completed test; `test_web_serve.py` snapshot/event test; live verification below |
| 2 | Panel test "foreground vs background row"; live screenshot |
| 3 | Panel test groups/counts/toggle/Finished membership |
| 4 | Panel test outcome badges and exit code, none on completed |
| 5 | `test_background_tasks.py` `last_activity_at` and ticker tests; panel ordering and rerender tests |
| 6 | Panel test 12 finished → 10 → all |
| 7 | Panel header test; `SessionPage.test.tsx` expand/restore; live width measurement before, expanded, restored |
| 8 | Panel row tests (title fallback, duration, icon-only stop); live screenshot against the issue image |
| 9 | Panel tests for output expand, sub-agent navigation, stop, live elapsed, empty state; `test_web_serve.py` kill and output routes for foreground |
| 10 | `bun run lint` (includes `shadcn/no-restyle`); live check in light and dark, recorded in `build.md` or `verify.md` |
| 11 | Group C diff; `bun run docs:build`; full validation list |

Profile checks: `acceptance_tests` = this table, copied into `build.md` with results. `docs` = Group C plus `bun run docs:build`.

Agent-side invariants (issue Scope), each with a test in Group A: no cap consumption; no `on_finished` / `background_result` for foreground; foreground absent from `background_task list`; `summary()` keys unchanged; model payload unchanged.

## Validation
```text
HOME=<scratch> uv run pytest tests/test_background_tasks.py tests/test_shell_tool.py tests/test_session_background.py tests/test_web_serve.py tests/test_api_types_codegen.py
uv run ruff check .
uv run ruff format --check .
uv run basedpyright
bun run web:api-types            # then git diff shows only the intended type additions
bun run test:web
bun run lint
bun run typecheck
bunx bun@1.4.4 run web:build     # twice; identical git status
bun run docs:build
HOME=<scratch> uv run pytest     # full suite before handoff
```
Known host noise (do not chase): `test_main_run_with_session_id_uses_saved_session_directory`, flaky `test_lost_manager_lease_rejects_new_live_sessions` (rerun once in isolation and once in the suite, record both).

Live verification (verify skill, scratch DB and workspace, rebuilt bundle): one turn asking the agent to run a quick foreground command, a failing one, a `sleep`-style command that prints periodically, and one `run_in_background` command. Record: foreground row appears under Running then Finished; badge difference; group defaults and counts; failed marker; reorder on output; stop on a foreground row; expand and restore widths; light and dark screenshots. This costs real tokens on the user's profile; if no profile is usable, record the gap and rely on the tests.

## Assumptions
- A foreground command killed by the panel reports `killed` on the row while the model sees the existing `interrupted` payload (exit 130).
- Sub-agent rows reorder only on start and end.
- Up to 50 finished foreground tasks are kept per live session; older ones drop from the panel.
- Expand widens the panel to 70% rather than hiding the chat.
- The topbar dot keeps meaning "background work is running".
- Task ids are not shown on rows; they appear in the expanded detail.

## Risks
- Shell tool path: tracking must never alter results or raise. Covered by the payload-equality test and suppressed tracking errors.
- Event volume: full list at up to 1 Hz while output flows, with long commands in the payload. Bounded by the 50-task cap; if `verify` shows lag, truncating `command` in `panel_summary()` is the follow-up, not part of this plan.
- `resize()` behaviour under jsdom may be a no-op; the unit test asserts state and no remount, the live check asserts widths.
