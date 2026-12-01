## Summary
The Background tasks panel today shows only what lives in the per-live-session `BackgroundTaskManager`: background shell tasks, foreground shell calls adopted after `yield_time_ms`, and background sub-agents. It receives them through the live snapshot and `background_tasks_updated` SSE events. Foreground shell calls never enter that manager. They exist only as timeline tool items, although the web display already tracks the main agent's running shell call ids and can stop them through a per-call interrupt route. To show them, the backend needs a new task source: a foreground kind on the task model and a last-activity timestamp, which does not exist today. That makes this a web API contract change on top of a full panel redesign. Risk stays high and the profile stays `build`.

## Findings

### Data path today (confirmed)
- `src/pbi_agent/tools/background_tasks.py:232-265` — `BackgroundTask` dataclass and `summary()`. The fields sent to the UI are `task_id, command, intent, kind ("shell"|"sub_agent"), sub_agent_id, working_directory, tool_call_id, status, exit_code, started_at, ended_at, elapsed_seconds`. There is no foreground/background flag and no "last output" time.
- `src/pbi_agent/tools/background_tasks.py:25-26` — status literals are `running|completed|failed|killed|timed_out` and kind literals are `shell|sub_agent`. They are mirrored in `src/pbi_agent/web/api/schemas/system.py:325-344` (`BackgroundTaskModel`, `BackgroundTaskOutputModel`) and in the generated `webapp/src/api-types.generated.ts:34,40,42,142`. `webapp/src/types.ts:153-154` re-exports them. `tests/test_api_types_codegen.py` and CI (`.github/workflows/tests.yml`) fail on generator drift (`bun run web:api-types` → `scripts/generate_api_types.py`), so any schema change must regenerate this file.
- `src/pbi_agent/tools/background_tasks.py:290-332` (`start`), `:334-370` (`adopt`), `:421-450` (`start_sub_agent`) — the only ways a task enters the manager. Task ids are `bg-<8 hex>` (`:394`).
- `src/pbi_agent/tools/background_tasks.py:372-380` — `_check_capacity` caps running tasks at `MAX_CONCURRENT_BACKGROUND_TASKS = 4` (`:30`) and raises once the manager is closed. Matters if foreground calls are registered in the same manager (inferred trap: parallel foreground shell calls could hit the cap or be refused).
- `src/pbi_agent/tools/background_tasks.py:640-670` — `_watch` sets `ended_at`, `exit_code`, `status`, then calls `_notify_changed()` and `on_finished(task)`. In web, `on_finished` → `_deliver_background_result` (`src/pbi_agent/web/session/follow_ups.py:402-441`) queues a `background_result` follow-up to the model and can auto-wake it. If foreground calls reused this path unchanged, the model would receive duplicate results (inferred trap).
- `src/pbi_agent/tools/background_tasks.py:691-697` — `_notify_changed` fires only on start, finish and sub-agent id assignment, never on output growth. `src/pbi_agent/tools/stream_buffer.py:25-89` (`StreamBuffer.append`) records no timestamps. So "latest output" time (AC5) is not tracked, and no event is sent when a running task produces output. Both need new backend work, and output-driven events need throttling (inferred).
- `src/pbi_agent/tools/background_task.py:86` — the model-facing `background_task list` returns `manager.list()`. Anything added to the manager becomes visible to the model unless filtered. Out of scope says agent-side background behaviour must not change.
- `src/pbi_agent/web/session/live_sessions.py:173-181` — one `BackgroundTaskManager` per live session, with `on_finished` and `on_changed` wired, set as `display.background_task_manager`. `:950-954` adds `manager.list()` to the live snapshot (`background_tasks`).
- `src/pbi_agent/web/session/follow_ups.py:389-400` — `_publish_background_tasks_updated` sends the full list on each change as SSE `background_tasks_updated`. `src/pbi_agent/web/session/events.py:424-426` mirrors it into the snapshot. Event schema is at `src/pbi_agent/web/api/schemas/events.py:130-136,418`.
- Routes `src/pbi_agent/web/api/routes/system.py:346-361` (`GET /sessions/{id}/background-tasks/{task_id}/output`) and `:364-379` (`POST .../kill`) go through `follow_ups.py:443-462`. Both work only while a live session exists. A missing task or live session gives 404.
- Frontend: `webapp/src/events.ts:15,173-177` validates the event. `webapp/src/store.ts:58,113,755-756` keeps `backgroundTasks` (replaced wholesale on each event) and `:1134` hydrates it from the snapshot. `webapp/src/api.ts:834-866` has `killBackgroundTask` and `getBackgroundTaskOutput`.

### Panel and session page (confirmed)
- `webapp/src/components/session/BackgroundTasksPanel.tsx` (283 lines) has props `sessionId, tasks, onKill, onClose`. It renders one flat list in server insertion order (no sorting) and a header with "Background tasks" plus `N running · M finished` and a close button only. Each row is a `Card`-like div with a status `Badge` (plus ` · exit N`), `task_id · elapsed`, intent or `<code>` command, and a destructive "Kill" text button while running. Shell rows are a `Collapsible` that fetches output on expand and refetches on status change or each second while anything runs (`:95-99`). Sub-agent rows navigate to `/sessions/{id}/sub-agents/{sub_agent_id}`. Live elapsed comes from `useNow` (1 s tick) and `started_at`. `formatElapsed` is exported and tested.
- `webapp/src/components/session/SessionPage.tsx:277-284` — side panels share one `sidePanel` state (`"background" | "terminal" | "todo" | files…`), so only one is open at a time. `:1427-1452` is the topbar toggle `data-topbar-control="background-tasks"` with a running-count indicator based on `status === "running"` (`:545-546`). Including foreground tasks will change that count (inferred). `:1706-1772` is a horizontal `ResizablePanelGroup` (`react-resizable-panels ^4.11.2`, `webapp/src/components/ui/resizable.tsx`): chat panel `defaultSize 50% / minSize 30%`, side panel `id="session-files"` `defaultSize 50% / minSize 25%`. No existing side panel has an expand/maximize control. The only "fullscreen" precedent is `ToolImageGallery.tsx:114` (`DialogContent size="fullscreen"`). How to implement "expand" (resize the panel imperatively, hide the chat, or use a dialog) is open for the planner. The chat panel must not remount (`SessionPage.test.tsx:905-925` asserts this).
- `SessionPage.tsx:1706-1708` — the panel is hidden on sub-agent routes (`!isSubAgentRoute`).

### Foreground shell calls today (confirmed)
- `src/pbi_agent/tools/shell.py:185-197` — with a display (web), foreground calls run via `_run_interruptible` (`:358-424`). It spawns `AttachedProcess` with `StreamBuffer`s, polls for interrupt, and at `yield_time_ms` calls `_yield_or_kill` (`:427-485`), which `adopt`s the process into the manager under the same `tool_call_id`. A command that outlives `yield_time_ms` therefore already shows up as a task, but only from the moment it is handed off: `started_at` is backdated (`:353-365`) and the row appears late. If foreground tasks are added, the foreground entry and the adopted background task share a `tool_call_id`. Whether to keep one row or two is open for the planner (inferred).
- `src/pbi_agent/tools/shell.py:279-281` — the manager is reached via `context.display.background_task_manager`. `src/pbi_agent/agent/session/background.py:121-150` with `runtime.py:1571` gives sub-agent child displays their own manager (`own=True`), so the live-session manager on the main display only ever sees main-agent calls. That is useful for the "main agent only" scope (confirmed wiring; inference that it suffices).
- `src/pbi_agent/web/display.py:781-791,866-871,1205-1211` — `tool_execution_start` already collects the ids of running main-agent `shell` calls (`owner_id` None for the main agent, the sub-agent id otherwise) into `_ToolInterruptController` (`:512-545`), and removes each one when its result arrives. So the web display already knows exactly which foreground shell calls are running, but it publishes them only as timeline `tool_group` items, not as tasks.
- Foreground calls produce no live output to the UI. The timeline card gets output only in the final result (no streaming event exists; `rg output_delta` finds nothing). Showing a running foreground task's output in the panel (AC9 expand) needs a source such as the `AttachedProcess` buffers, which the manager or the panel output route cannot reach today (inferred).
- User `!` commands go through `live_sessions.py:716` with `background_handoff=False`, a separate path that is out of scope.

### Stopping foreground calls (confirmed)
- Running main-agent foreground shell calls can already be stopped: `POST /api/sessions/{session_id}/tool-calls/{call_id}/interrupt` (`src/pbi_agent/web/api/routes/system.py:435-455`, body `sub_agent_id`) → `display.request_tool_interrupt` → `_interrupt_requested` in `shell.py:488-496` kills the process tree and returns `_interrupted_payload` with `exit_code: 130` (`shell.py:545-557`). The timeline Stop button uses it (`webapp/src/api.ts:919-940`, `SessionPage.tsx:498-513`). Tested by `tests/test_web_serve.py:8862` (`test_saved_session_tool_call_interrupt_endpoint_targets_shell_only`) and `tests/test_shell_tool.py:187,227,269,298`. The panel's stop for a foreground row can reuse this route or go through a task-id kill route; that is the planner's choice.

### Timestamps (confirmed)
- Available: `started_at` and `ended_at` as epoch seconds (`time.time()`) and `elapsed_seconds`, on the task and in the API. Not available: latest-output time for any task kind. For sub-agent tasks, "output" arrives only at the end (`_watch_sub_agent`, `background_tasks.py:672-689`). What "latest output" means for a sub-agent row (start/end only, or sub-agent activity events) is open for the planner. Timeline items carry `createdAt`/`updatedAt` client-side, but no backend field links them to tasks.

### Persistence (confirmed from code, live check limited)
- Tasks are in memory only, in the live session's manager. They are not written to the session DB (`session_store.py` is untouched by background tasks). A page reload while the live session is alive restores them through the snapshot (`store.ts:1134`). Ending the live session calls `manager.close()` (`src/pbi_agent/web/session/workers.py:86-87`), which kills running tasks. Reopening a saved session later or restarting the server creates a new, empty manager (inferred from `live_sessions.py:173`). Foreground tasks that "match" this need no DB change, so the session DB persistence trigger is not hit.

### Docs (confirmed)
- No user-facing doc describes the panel. `docs/web-ui.md` (sections: Primary navigation, Sessions, …, Local-only commands) never mentions it. `docs/tools.md:84,126,136-148` covers `background_task` and `yield_time_ms` handoff from the model's side. The only panel mentions are in changelogs (`docs/changelog/v0.59.0.md:12`, v0.42/v0.45/v0.47/v0.50/v0.52). AC11 therefore likely means adding a panel section, probably in `docs/web-ui.md` under Sessions (inferred), and checking that `docs/tools.md:126` still holds.

### Tests covering these surfaces (confirmed)
- `webapp/src/components/session/BackgroundTasksPanel.test.tsx`: 5 tests (empty state, list+kill+close, sub-agent label and navigation, failed sub-agent output, `formatElapsed`). Several assert the current "Kill" text and the flat layout and will need rewriting.
- `webapp/src/components/session/SessionPage.test.tsx:905-925` covers panel toggling and no chat remount. `SessionTimeline.test.tsx` covers background result parsing (not in scope, but it must not regress).
- Python: `tests/test_background_tasks.py` (30 tests, manager), `tests/test_session_background.py` (6), `tests/test_shell_tool.py` (foreground, adopt, interrupt), `tests/test_web_serve.py:14090` (snapshot plus output route end to end), `:8862` (tool-call interrupt), `tests/test_api_types_codegen.py` (generated types drift), `tests/test_sub_agent_tool.py`, `tests/test_tool_registry.py`.

### Not already done or duplicated (confirmed)
- `git log -- BackgroundTasksPanel.tsx`: last change `3ea27f88` (#374). No open branch or commit adds grouping or foreground tasks. Tree: only `TODO.md` (conductor) and this task dir are dirty, with no overlap with project code.

## Reproduction
New work, so there is no bug to reproduce. I recorded a live baseline of the current panel on `master` (v0.69.0, committed bundle, not rebuilt so tracked files stay untouched) using the verify scratch-server recipe:

```text
Scratch DB: fresh $S/sessions.db (the read-only copy of ~/.pbi-agent/sessions.db failed in this sandbox: "sqlite3.OperationalError: unable to open database file"; a fresh DB is enough for an empty session)
Server: PBI_AGENT_SESSION_DB_PATH=$S/sessions.db uv run --directory $S/ws --project <repo> pbi-agent web --port 7445 --no-open
POST /api/sessions {"title":"gh475 baseline"} -> fca91877b210436fb6cb495318944934 (no live turn, no tokens)
Opened /sessions/<id>, clicked "Open background tasks"
Panel measurement (viewport 1024px):
  panelW 487.5 (≈50% default), panelH 768
  header text: "Background tasks / 0 running · 0 finished"
  buttons in panel: ["Close background tasks panel"]   (no expand action)
  body: "No background tasks / Shell commands and sub-agents started in the background appear here."
Stopped: kill PID, port 7445 free, pgrep shows no server.
```

The populated panel (rows, badges, Kill, expand output) was not baselined live: getting tasks into it takes a real model turn with real tokens on the user's profile. Its behaviour is described from code and tests above. The issue's design reference (432×1013, dark) shows: header actions trash / expand / close; a "Running 1" label; a "Finished 16" group with a chevron; compact rows with the title left and duration right; a square stop icon on running rows; sub-agent rows with a trailing `>` after the title; shell rows with a leading `>` chevron; and a "Show more" link at the end. The trash icon and the nested "N tasks" rows in the screenshot are explicitly out of scope.

## Unknowns
- How foreground tasks reach the panel. Options include registering them in `BackgroundTaskManager` (must not hit the cap, deliver `background_result` follow-ups, appear in the model-facing `background_task list`, or be killed or listed differently in CLI `run` and sub-agents), a separate tracker fed by the web display, or merging timeline tool items client-side. Planner decision. Settled by constraints in the issue (no agent-side behaviour change).
- Row identity when a foreground call is adopted to the background at `yield_time_ms`: one row that switches kind, or two rows. Planner decision.
- What last activity means for sub-agent tasks, and how often output-activity events are sent (throttling). Planner decision.
- Output viewing for a running foreground task: the existing output route reads only manager tasks. Planner decision on whether running foreground output is fetched live or only after completion. AC9 requires only that expanding works.
- How "Expand" is implemented in the `react-resizable-panels` layout without remounting the chat. Planner decision. The issue assumption fixes the behaviour (wider or full view, reversible).
- Panel title and empty-state copy ("Background tasks" / "No background tasks") once foreground tasks are listed. Copy decision for the planner. The issue keeps the panel name.
- No item needs a human: the issue's Open Assumptions settle persistence, stop, page size and header summary.

## Scope estimate
- Surfaces: python (tool or manager, web session, schemas), frontend (panel, session page, types, generated API types, tests, tracked bundle), docs.
- Likely files or areas: `src/pbi_agent/tools/background_tasks.py` and/or `src/pbi_agent/tools/shell.py` and/or `src/pbi_agent/web/display.py`; `src/pbi_agent/web/session/{live_sessions,follow_ups}.py`; `src/pbi_agent/web/api/schemas/system.py` (possibly `routes/system.py`); `webapp/src/api-types.generated.ts`; `webapp/src/types.ts` / `api.ts`; `webapp/src/components/session/BackgroundTasksPanel.tsx` (+ test); `webapp/src/components/session/SessionPage.tsx` (+ test); `docs/web-ui.md` (maybe `docs/tools.md`); `tests/test_background_tasks.py`, `tests/test_shell_tool.py` or `tests/test_web_serve.py`; `src/pbi_agent/web/static/app/**` (index.html plus rebuilt chunks).
- Size: about 12-16 source, test and doc files plus several bundle files, so roughly 18-30 files in the diff. Roughly 700-1200 changed lines excluding the minified bundle.

## Risk and profile
- risk: high. Triggers hit: web API contracts (`schemas/system.py` task model fields, generated `api-types.generated.ts`, `webapp/src/types.ts`, likely `api.ts`); shell tool path (`src/pbi_agent/tools/shell.py`) likely touched if foreground calls are registered there (avoidable only if the hook lives in `web/display.py`); diff over about 15 files and likely over 500 lines. Not hit: session DB schema (persistence stays in memory), providers, CI, dependencies.
- profile: keep `build`. It is a new capability plus a redesign; nothing points to a stricter type.

## Verdict
intake: proceed — The facts are established and every open question is a design choice that the planner or plan gate can settle within the issue's binding assumptions. No human decision is blocking.
