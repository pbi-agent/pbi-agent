# Review

## Summary
- Verdict: CHANGES_REQUESTED
- Files reviewed: 102
- Findings: CRITICAL 0 | HIGH 0 | MEDIUM 2 | LOW 0
- Verification: PASS 12 | FAIL 2 | BLOCKED 1 | N/A 1

## Findings

### [MEDIUM] Completed `pbi-task list` cards show “Running” and omit the tasks
- Location: webapp/src/components/session/ToolResult.tsx:119-140, webapp/src/components/session/ToolResult.tsx:160-174
- Expected: A completed list request displays the returned task IDs and statuses, independently of whether those tasks are running.
- Actual: The shell card interprets a missing exit code as “Running” even when the call has finished. It reads stdout and stderr but not the helper's `tasks` array.
- Evidence: The real helper returned task `bg-a91bc994`, status `completed`, exit code 0. Rendering that result in `ToolResult` with completed metadata and `running={false}` produced `List session tasks.RunningshellInputpbi-task listStdout(empty)Stderr(empty)`.
- Impact: Users inspecting the timeline see an apparently unfinished call and cannot identify the listed tasks from its result.
- Reproduction: Start `echo hello` via shell with `async_after_ms: 0`, let it finish, then call `pbi-task list` in the same session. Inspect the completed tool card.

### [MEDIUM] Interactive launch loses quoting for a single executable path
- Location: src/pbi_agent/tools/shell_commands.py:79
- Expected: `pbi-task start -- COMMAND [ARG ...]` preserves the quoted executable name with or without arguments.
- Actual: After `shlex.split` removes quotes, the single-word branch passes the word directly to a shell. The shell splits a path containing spaces again. Only the multi-word branch uses `shlex.join`.
- Evidence: A workspace executable named `demo program` pointing to `/bin/pwd` returned exit 127 and `/bin/sh: ./demo: No such file or directory` instead of printing the workspace path.
- Impact: A valid interactive program fails to start or a different executable matching the first part of the path runs.
- Reproduction: In a temporary POSIX workspace, create a symlink named `demo program` to `/bin/pwd`. Submit `pbi-task start -- "./demo program"` through the shell tool and read `pbi-task output ID` after completion.

## Verification

| Scenario | Expected | Actual | Status |
|----------|----------|--------|--------|
| Change inventory | Include all work relative to origin/master | HEAD matched origin/master; 91 tracked changes, 11 untracked, none staged; diff whitespace check clean | PASS |
| Python static checks | No diagnostics | Ruff lint and format clean; basedpyright 0 errors or warnings | PASS |
| Python suite | Applicable tests pass | Initial Ctrl-C test timed out; passed alone. An interrupted rerun was restarted; full run 2,607 passed, 11 platform skips | PASS |
| Web static checks | Lint and type checks clean | ESLint and TypeScript passed | PASS |
| Web tests | Profile, timeline and regression tests pass | Vitest 967 passed in 63 files; non-fatal React act warnings | PASS |
| Packaged SPA | Reproducible tracked assets | Bun 1.4.4 rebuild matched submitted files byte for byte; chunk size warning | PASS |
| Distribution and docs | Successful builds | uv built wheel and sdist; VitePress rendered successfully | PASS |
| CLI and visibility | Document exact names; reject ask_user in flags | Help and guide list defaults and opt-ins; invalid flag returned Interactive mode guidance | PASS |
| Tool contracts | Honor lists, interactive exclusions, delegation and image constraints | Local registry, session, provider adapter, sub-agent and media tests passed | PASS |
| Shell recovery | Share 12,000 characters and retain displaced data | Direct run returned 6,000 characters per stream; recovery log contained middle checkpoint and reported complete | PASS |
| Background lifecycle | Handoff, input, delta reads, cancellation and cleanup work | Background manager and helper lifecycle tests passed on full rerun | PASS |
| Local UI and cleanup | Serve packaged settings and stop processes | Bootstrap succeeded; after initial browser profile lock, Chromium with fresh profile rendered Settings and Model Profiles. No listeners remained on 7493 or 9493 | PASS |
| Task list card | Completed status and visible task details | Running label, empty streams, no task ID | FAIL |
| Quoted interactive executable | Run the specified program | Shell split its path; exit 127 | FAIL |
| Live model-backed chat | Verify actual provider tool calls and responses | External services excluded; only local tests and isolated UI used | BLOCKED |
| Platform-specific suite | Linux desktop and Windows PowerShell/ConPTY | 11 tests not applicable on macOS | N/A |

## Blockers

Live provider-backed chat was not exercised because external calls were out of scope. The isolated browser had no configured model profiles. Provider and interactive-turn behavior was tested locally, not against a live model.
