# Review of PR 546: scheduled tasks

- [x] Read the storage, service, web and CLI code behind the three findings.
- [x] Regression tests that fail on the PR head, one per finding.
- [x] An edit never restores a time that was already claimed; test passes.
- [x] A CLI run keeps the deadline it started with; test and upgrade of existing databases pass.
- [x] The latest result is the one that ended last; test passes.
- [x] Quality gate, Ruff, basedpyright and full pytest pass.
- [x] Original Chrome tab: 884/873px crosses the 880px split threshold.
- [x] Confirmed concurrent scrollbar-stable edit in both diff scrollers.
- [-] No duplicate implementation or regression test; concurrent work owns the fix.
- [x] Original tab isolated overflow check: stable gutter held 873px. Frontend suite skipped (inspection only).
- [x] Estimated validation refactor scope.
- [x] Inspect trusted root sources and shared path callers.
- [x] Return server-owned roots and consolidate containment guards.
- [x] Add regression coverage for folder selection and file escapes.
- [x] 380 web tests, Ruff, basedpyright and quality passed; API types unchanged. CodeQL unavailable locally; GitHub rerun pending.
- [x] Conflicts of a pull request: **Fix** next to its state, and the next step once everything is committed, hand them to the agent.
- [x] Tests for both places, also with failed checks and merged requests; docs updated.
- [x] 1,591 web tests, lint, types, quality gate, bundle and docs builds passed; driven live against a stand-in for `gh`.
