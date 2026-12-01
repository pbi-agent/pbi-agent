fix: done

# Fix 2 — gh-475 (quality-2.md finding)

## Finding fixed

1. **Bring background_tasks.py back under 1k lines (major).**
   - The process layer moved verbatim into the new module `src/pbi_agent/tools/attached_process.py`. The move was a line-range slice done by a script, so the code bodies are unchanged. The moved items are:
     - `TTY_UNSUPPORTED_ERROR`
     - `_ANSI_ESCAPE_RE`
     - `TerminalInput`
     - `AttachedProcess`
     - `clean_tty_text`
     - `spawn_attached_process`
     - `_spawn_tty_process`
     - `_acquire_controlling_terminal`
     - `_pump_terminal`
     - `_pump`
     - `_READ_CHUNK`
   - The new module has its own docstring and imports. It depends only on the stdlib and `stream_buffer.StreamBuffer`.
   - `background_tasks.py` now imports `AttachedProcess`, `TerminalInput`, `clean_tty_text` and `spawn_attached_process` from `attached_process`. It still uses all four, so they stay importable from `pbi_agent.tools.background_tasks` too.
   - Ruff `--fix` removed the stdlib imports that `background_tasks.py` no longer uses: `codecs`, `contextlib`, `os`, `re` and `cast`.
   - Call sites were updated to import directly from the new module:
     - `src/pbi_agent/tools/shell.py`: `AttachedProcess`, `clean_tty_text` and `spawn_attached_process`. `shell.py` still binds the same names at module level.
     - `tests/test_background_tasks.py` and `tests/test_web_serve.py`: `spawn_attached_process`.
   - Patch-target audit:
     - Searching `rg "background_tasks\." tests src` and string targets `pbi_agent.tools.background_tasks.*` found no monkeypatch or `mock.patch` on `background_tasks` module attributes.
     - The only related monkeypatches are `raw_output.raw_output_dir` and `foreground_tasks.MAX_FINISHED_FOREGROUND_TASKS`. Neither is affected.
     - No test patches `shell_tool.spawn_attached_process`, `shell_tool.clean_tty_text` or the private helpers that moved (`_pump`, `_pump_terminal`, `_spawn_tty_process`, `_READ_CHUNK`).
     - `shell.py` has its own separate `_ANSI_ESCAPE_RE`, which was left untouched.
   - Behaviour change: none.

## Line counts

```text
background_tasks.py   1021 -> 805
attached_process.py   new, 238
foreground_tasks.py   135 (unchanged)
```

## Files changed (this fix)
- `src/pbi_agent/tools/attached_process.py` (new)
- `src/pbi_agent/tools/background_tasks.py`
- `src/pbi_agent/tools/shell.py` (imports only)
- `tests/test_background_tasks.py` (imports only)
- `tests/test_web_serve.py` (one import line only)

No `webapp/` files were touched, so the frontend checks (`test:web`, `lint`, `typecheck` and `web:build`) were skipped.

## Validation

pytest ran with `HOME=/private/tmp/claude-501/-Users-drod--claude-spares-spare-m8WQeA/e1d5221f-6462-4f21-8efb-47d2cb7ccb33/scratchpad/home`.

```text
$ uv run ruff check .
All checks passed!
$ uv run ruff format --check .
655 files already formatted
$ uv run basedpyright
0 errors, 0 warnings, 0 notes
$ HOME=<scratch> uv run pytest --deselect tests/cli/test_sessions.py::DefaultWebCommandTests::test_main_run_with_session_id_uses_saved_session_directory
2740 passed, 11 skipped, 1 deselected in 50.06s
```
