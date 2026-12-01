# TODO

- [x] Fix case-sensitive path assertion in `tests/cli/test_sessions.py` (macOS `$TMPDIR` has `/T/`, session store lowercases directories)
- [x] Run the full pytest suite without `-x`
- [x] Run ruff check, ruff format --check, basedpyright
- [x] Store case-preserved `root_path` on sessions; `run --session-id` uses it instead of the lowercased key
- [x] Pass `root_path` from web saved sessions, kanban tasks, and runtime session creation
- [x] Tests: store column/migration/fork, runtime root selection, exact-case CLI assertion
- [x] Full pytest (2748 passed, 11 skipped), ruff, format, basedpyright
- [-] Backfill `root_path` for existing sessions (dropped: no migrations/shims unless asked)
- [x] `explore_workspace`: comma-joined search `root` error now suggests an array (error only, no comma splitting)
