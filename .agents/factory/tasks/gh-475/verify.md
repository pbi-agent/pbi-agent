# Verify: gh-475

verify: pass

## Validation (conductor, working tree after fix 2)

```text
uv run ruff check .                 All checks passed!
uv run ruff format --check .        656 files already formatted
uv run basedpyright                 0 errors, 0 warnings, 0 notes
HOME=<scratch> uv run pytest --deselect <known temp-path case test>
                                    2740 passed, 11 skipped, 1 deselected
uv run pytest tests/test_api_types_codegen.py   5 passed
bun run lint                        exit 0
bun run typecheck                   exit 0
bun run test:web                    63 files, 963 passed
bunx bun@1.4.4 run web:build        exit 0, git status unchanged by the rebuild
bun run docs:build                  exit 0
```

Deselected: `tests/cli/test_sessions.py::DefaultWebCommandTests::test_main_run_with_session_id_uses_saved_session_directory` (known host failure on temp-path case, listed in task.md; not caused by this diff).

## Live check (full, source changed in fix 1 and fix 2 after the build live check)

Scratch server on port 7447, DB copy, fixture workspace, profile `worker-nano`, one user turn that ran a foreground `sleep 4; echo fg-ok`, a background 60 s tick loop and a foreground `sleep 2; exit 3`. Dark theme, then light. Server stopped and port freed afterwards; theme reset to `system`.

- Panel text with the loop running: `Running 1` (Background tick loop, `Background` badge, live elapsed, icon-only "Stop Background tick loop") and `Finished 2`, Running open and Finished closed.
- Finished opened: `Foreground sleep then exit 3` with `Failed · exit 3`, then `Foreground sleep and echo` with no badge. The later-ended task is first.
- Header buttons: "Expand background tasks panel", "Close background tasks panel"; no clear action. Expand: panel width 396 → 554.4; the button became "Restore background tasks panel size"; restore → 396.
- Row expanded: `bg-6b806e76 · foreground · exit 0`, Input `sleep 4; echo fg-ok`, Output `fg-ok`.
- Stop clicked in the panel on the background loop: the row moved to Finished as `Background` + `Killed`, first in the group; Running group disappeared (`Finished 3`).
- After reload (light theme): `Finished 3` collapsed by default; opened, same three rows and badges, readable in light. No console errors.

Not exercised live (unit tests only): "Show more" (needs more than 10 finished tasks), a running row moving up on new output (needs two running tasks), a foreground row seen under Running (seen live by the build worker, build-b.md), Stop on a running foreground row.

Observation, not verified on base and outside this diff's scope: after the panel Stop, the wake turn of the `worker-nano` model replied that it had not run the commands and did not recognize the background result. The kill follow-up path is unchanged by this task (tests in `test_background_tasks.py`, review-1.md); the session ran with tool history off.

## Acceptance criteria

| # | Verdict | Evidence |
| --- | --- | --- |
| 1 | pass | Live: foreground commands listed and in Finished when done; under Running seen in build-b.md; `test_background_tasks.py` foreground registry tests |
| 2 | pass | Live: `Background` badge on the background row only, dark and light |
| 3 | pass | Live: Running open, Finished closed, counts 1/2 then 3, both toggled; killed and failed rows in Finished |
| 4 | pass | Live: `Failed · exit 3`, `Killed`; successful row has no badge |
| 5 | pass | Live: most recently ended first in Finished; output reordering by `BackgroundTasksPanel.test.tsx` and the ticker tests |
| 6 | pass | `BackgroundTasksPanel.test.tsx` Show more test (10 rows, then all) |
| 7 | pass | Live: expand and close only; 396 → 554.4 → 396 from the same control |
| 8 | pass | Live screenshots: compact rows, title left, duration right, icon-only stop |
| 9 | pass | Live: output view, stop, live elapsed; sub-agent navigation and empty state by panel tests |
| 10 | pass | Live in dark and light; lint (`shadcn/no-restyle`) clean |
| 11 | pass | `docs/web-ui.md` section; docs:build and all checks above pass |
