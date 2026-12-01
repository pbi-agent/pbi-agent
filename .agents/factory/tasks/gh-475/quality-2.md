findings: 1

### Code Quality Findings

1.
- `title: Bring background_tasks.py back under 1k lines`
- `severity: major`
- `file:line: src/pbi_agent/tools/background_tasks.py:100`
- `issue: After the registry/ticker extraction the file still crosses 858 → 1021 lines, mixing process spawning/TTY plumbing, the task manager and model-facing result rendering in one module.`
- `fix: Move the self-contained process layer (TerminalInput, AttachedProcess, clean_tty_text, spawn_attached_process, TTY helpers, _pump) into e.g. tools/attached_process.py; re-export or update shell.py imports.`

### Overall Assessment

Round 1 duck-typing and SessionPage findings are resolved; land after a mechanical split restores the file-size budget.
