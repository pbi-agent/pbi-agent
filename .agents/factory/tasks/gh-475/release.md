## Release
- commit: c4346eb3 feat(web): group and redesign the Background tasks panel
- branch: feat/background-tasks-panel-redesign — deleted (local and remote, via `gh pr merge --delete-branch`)
- pr: https://github.com/pbi-agent/pbi-agent/pull/476
- merge: merged — merge commit 7882b0de68c4b127321910259ff9000e43fe8894
- pr checks: run 46755370648 — `terminal-windows` pass (1m2s), `test` pass (8m29s)
- ci: merge commit runs — 46756943175 Deploy Docs: green; 46756943186 Tests: failed
- issue: https://github.com/pbi-agent/pbi-agent/issues/475 — no comment posted (stopped). `Closes #475` in the PR body closes the issue on merge.
- local: `master` is up to date with `origin/master` at 7882b0de. `TODO.md` is left unstaged as before.

Staged scope: the task-scoped source, test, docs and webapp files listed in build.md, fix-1.md and fix-2.md. It also included the rebuilt bundle under `src/pbi_agent/web/static/app` (index.html plus 6 renamed chunks) and `.agents/factory/tasks/gh-475/`. Before branching, `git rev-list origin/master..master` was empty.

## Failures
The Tests run on the merge commit failed one test. The same suite passed on the PR head.

```text
FAILED tests/test_openai_provider.py::test_openai_request_turn_does_not_retry_insufficient_quota - assert [1.0, 1.0, 1....1.0, 1.0, ...] == []
  Left contains 9317 more items, first extra item: 1.0
1 failed, 1467 passed in 405.36s (0:06:45)
```

Likely cause (operator analysis, not verified). The likely cause is in this PR's code, not the provider.
- The test monkeypatches `pbi_agent.providers.openai_provider.time.sleep`. That replaces `time.sleep` for every caller in the process.
- The new foreground activity ticker (`src/pbi_agent/tools/foreground_tasks.py:121`, `time.sleep(self._interval)` with a default interval of 1.0) loops on `time.sleep`.
- A ticker thread left running by an earlier test (a manager with a running task that was never closed) would spin on the patched no-op sleep and append 1.0 thousands of times. That matches the 9317 entries.
- The result depends on test order and timing, which is why the PR run passed.

Suggested fix:
- Have the ticker wait on a `threading.Event` (`stop_event.wait(interval)`) instead of `time.sleep`, and stop it in `close()`.
- Make sure the tests that start a ticker close their managers.

## Verdict
release: stopped — PR #476 merged but CI Tests on merge commit 7882b0de failed (leaked foreground ticker thread hits a globally patched time.sleep in test_openai_provider)
