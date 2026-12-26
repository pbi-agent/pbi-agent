# Review of PR 546: scheduled tasks

- [x] Read the storage, service, web and CLI code behind the three findings.
- [x] Regression tests that fail on the PR head, one per finding.
- [x] An edit never restores a time that was already claimed; test passes.
- [x] A CLI run keeps the deadline it started with; test and upgrade of existing databases pass.
- [x] The latest result is the one that ended last; test passes.
- [x] Quality gate, Ruff, basedpyright and full pytest pass.
