---
id: gh-488
type: build
type_reason: Unlabelled request for a new web preference default, not a defect.
source: https://github.com/pbi-agent/pbi-agent/issues/488
risk: high
risk_triggers: 16 product paths counting rebuilt asset replacements; factory records
stage: learn
status: done
---
# Enable Interactive mode by default in web chat
## Goal
Default web chat to enabling ask_user without changing explicit choices, presentation, tool behavior, API or CLI.
## Acceptance criteria
- Fresh browser shows on and enables ask_user on session creation and messages.
- Both saved choices survive reload; toggling persists. Test fresh and saved off.
- API omission and CLI defaults unchanged.
- Pass test:web, lint, typecheck, web:build under Bun 1.4.4 with tracked bundle. Update relevant docs/UI copy and build docs.
## Environment notes
Clean master synced to origin/master. System Bun 1.4.5; use pinned 1.4.4 for build. Use grep instead of rg.
## Links
[Issue 488](https://github.com/pbi-agent/pbi-agent/issues/488)
## Stage files
- intake.md
- plan.md
- build.md
- review-1.md
- quality-1.md
- verify.md
- release.md
- learn.md
## Gate log
| stage | gate | decision | note |
| --- | --- | --- | --- |
| intake | auto | auto_pass | Proceed; reproduced off on base. Normal build. |
| plan | auto | auto_pass | All criteria covered, normal risk. |
| build | always_run | auto_pass | 971 tests, lint, types, web and docs builds passed again. High by path count. |
| review | auto | auto_pass | Correctness and quality clean in round 1. |
| verify | always_run | auto_pass | Full checks and browser passed; TTY timeout cleared on retry. |
| release | approve | approved_unchanged | Approve and release |
| learn | always_run | auto_pass | One proposal; five unchanged approvals |
## Stage log
| stage | round | result | note |
| --- | --- | --- | --- |
| intake | 1 | pass | Proceed; reproduced off on base. Normal build. |
| plan | 1 | pass | All criteria covered, normal risk. |
| build | 1 | pass | 971 tests, lint, types, web and docs builds passed again. High by path count. |
| review | 1 | pass | Correctness and quality clean in round 1. |
| verify | 1 | pass | Full checks and browser passed; TTY timeout cleared on retry. |
| release | 1 | shipped | PR #489, 9c35b3d5, CI green, issue closed |
| learn | 1 | pass | Path counting clarification proposed |
