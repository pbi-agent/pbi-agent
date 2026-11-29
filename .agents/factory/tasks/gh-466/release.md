## Release
- commit: 4cd5f876 Restore explore_workspace tool and remove read_image
- commit (separate, human decision): d9d3628a Add per-stage model rule to factory command (`.agents/commands/factory.md`)
- branch: feat/restore-explore-workspace — deleted (remote and local)
- pr: https://github.com/pbi-agent/pbi-agent/pull/467
- merge: merged — merge commit 61346f94b49c441e83357607f173c4577b03bb87
- pr checks: run 46199286630 — terminal-windows pass, test pass
- ci (merge commit on master): Tests 46199610976 green; Deploy Docs 46199611082 green; Release 46199611052 green; Graph Update 46199615153 green
- issue: https://github.com/pbi-agent/pbi-agent/issues/466 — CLOSED (via `Closes #466`); comment https://github.com/pbi-agent/pbi-agent/issues/466#issuecomment-7247206708
- local git: `master` at 61346f94, in sync with origin/master; only this file untracked

## Notes
- `ruff format --check .` passed before commit (608 files), no task-folder reformat needed.
- `git diff --cached --check` flagged a trailing blank line at EOF in `webapp/src/components/session/ToolResult.tsx` (left by removing `formatBytes`); removed it before committing (whitespace only, lint rerun pass, no bundle effect; CI drift check green).
- `git push` over HTTPS had no credential helper; pushed with a one-shot `-c credential.helper='!gh auth git-credential'` (no config change).

## Failures
None

## Verdict
release: shipped — PR #467 merged as 61346f94, PR checks and all post-merge CI runs green, issue #466 closed and commented
