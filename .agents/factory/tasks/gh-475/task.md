---
id: gh-475
type: build
type_reason: No labels; redesign plus new capability (foreground shell calls listed, grouping, ordering, expand) is an enhancement. Default build.
source: https://github.com/pbi-agent/pbi-agent/issues/475
risk: high
risk_triggers: Web API contracts (task model gains foreground/background flag and last-activity time; generated API types); shell tool path (`src/pbi_agent/tools/shell.py`) likely; diff about 18-30 files, 700-1200 lines excluding bundle. Confirmed by intake.
stage: done
status: done
---
# Redesign and group tasks in the Background tasks panel

## Goal
Redesign the web UI's Background tasks panel so it lists every shell command the main agent runs (not only background ones), separates running from finished work in collapsible groups, makes background and normal tasks visually distinct, and adopts the compact row layout of the issue's screenshot. Full text and screenshot: issue #475 (`gh issue view 475 --json body`). The issue body is a refined prompt agreed with the human on 2026-12-01; its Scope, Requirements and Open Assumptions sections are binding.

## Acceptance criteria
1. After the main agent runs a foreground shell command, it appears in the panel while running and moves to Finished when done.
2. A background task and a normal (foreground) task shown side by side are visually distinguishable on the row, without expanding it.
3. Opening the panel with both running and finished tasks shows a Running group expanded and a Finished group collapsed, each with a correct count; both can be toggled. Finished holds completed, failed, killed and timed-out tasks.
4. A failed, killed or timed-out task is identifiable in the Finished group without expanding it (outcome marker, exit code where available). A successful one shows no badge.
5. Within each group tasks are ordered newest first by last activity (latest of start, latest output, end): a running task that produces new output moves to the top of Running; the most recently ended task is first in Finished.
6. With many finished tasks, only a subset is shown until "Show more" is used.
7. The panel header has expand and close actions and no clear/trash action. Expand enlarges the panel to a wider or full view and is reversible from the same control.
8. Rows follow the screenshot: compact, title (intent, or command when no intent) left, duration right, icon-only stop control on running tasks.
9. Existing abilities still work: expanding a shell task to see command and output, opening a sub-agent's session from its row, stopping a running task, live elapsed time, empty state.
10. The design uses existing UI primitives and semantic theme tokens and works in light and dark themes.
11. User-facing docs describing the panel reflect the new behaviour; frontend and backend checks for the touched surfaces pass.

Out of scope: any clear/trash action; user `!` shell commands; shell calls made inside sub-agents (including nested "N tasks" rows under a sub-agent); changes to how the agent starts, manages or is notified about background tasks; changes to the session timeline's shell cards.

Assumptions (from the issue): roughly 10 finished rows before "Show more"; group counts replace the "N running · M finished" header summary; foreground shell tasks are needed for the live session only, persistence across reload matches what finished background tasks do today; a running foreground shell command can be stopped from the panel like a background one.

## Links
- Issue: https://github.com/pbi-agent/pbi-agent/issues/475
- Panel: `webapp/src/components/session/BackgroundTasksPanel.tsx`; tracked bundle `src/pbi_agent/web/static/app`
- Memory: `.agents/memory/tools.md` (shell, background shell), `.agents/memory/web.md`

## Environment notes (intake)
- Branch `master`, clean tree, in sync with `origin/master` (no unpushed commits).
- Conductor runs in Claude Code: stage agents are Agent-tool sub-agents told to follow `.agents/agents/<name>.md` and its referenced `.agents/commands/<cmd>.md`.
- Known host issues (MEMORY.md): run pytest with `HOME=<scratch>` (tests write to real `~/.pbi-agent/auth.json`); `test_main_run_with_session_id_uses_saved_session_directory` fails on temp-path case; flaky `test_lost_manager_lease_rejects_new_live_sessions`; web tests occasionally flaky under load.

## Stage files
- task: task.md
- intake: intake.md
- plan: plan.md
- build: build.md (groups: build-a.md, build-b.md, build-c.md)
- review: review-1.md
- quality: quality-1.md, quality-2.md, quality-3.md
- fix: fix-1.md, fix-2.md
- verify: verify.md
- release: release.md
- learn: learn.md

## Gate log
| stage | gate | decision | note |
| --- | --- | --- | --- |
| intake | auto | auto_pass | `intake: proceed`; type build and risk high confirmed; no blocking unknowns; live baseline of empty panel only |
| plan | auto | auto_pass | `plan: ready`; three groups (backend, frontend, docs); foreground registry separate from the model-facing manager API; risk high unchanged |
| build | always_run | auto_pass | `build: checks-pass`; conductor reran checks; diff is 16 source/test/docs files (1730+/222-) plus 13 bundle files; type build and risk high confirmed (API schema, `shell.py`, size) |
| review | auto | auto_pass | reviewer clean in round 1, code-quality-reviewer clean in round 3; 2 fixes |
| verify | always_run | auto_pass | `verify: pass`; full validation and full live check (dark, light) on port 7447; Show more and output reorder by unit tests only |
| release | approve | approved_unchanged | Human approved at the single gate, no changes requested. Release then stopped: PR 476 merged, Tests on the merge commit red; task blocked |
| learn | always_run | auto_pass | `learn: 6 proposals`; ledger rows appended, MEMORY.md updated |

## Stage log
| stage | round | result | note |
| --- | --- | --- | --- |
| build | 1 | pass | Conductor rerun: ruff check, ruff format --check, basedpyright clean; pytest 2740 passed, 11 skipped, 1 deselected (known temp-path case test) with scratch HOME; test:web 963/963; lint, typecheck pass; `bunx bun@1.4.4 run web:build` no further drift; docs:build pass. Live check (worker, one paid turn) covered groups, badges, expand; Show more, output reorder and panel Stop are unit-test only. |
| review | reviewer 1 | No findings. | Model view, shell path, thread safety, handoff, contract alignment checked; Stop race at handoff judged tiny and accepted, not a finding |
| review | quality 1 | findings: 2 | Blocker: `background_tasks.py` passes 1k lines and `shell.py` probes the manager defensively; Major: expand/restore logic spread in `SessionPage.tsx`, extract a hook |
| review | fix 1 | fix: done | New `tools/foreground_tasks.py` and `hooks/useExpandableSidePanel.ts`; `shell.py` probes removed; `background_tasks.py` 1061 → 1021 lines (still over 1k). Conductor rerun: ruff, format, basedpyright, lint, typecheck pass; pytest 2740 passed, 11 skipped, 1 deselected; test:web 963/963; bundle rebuild no drift |
| review | quality 2 | findings: 1 | Round 1 findings resolved; Major: `background_tasks.py` still 1021 lines, move the process/TTY layer to its own module |
| review | fix 2 | fix: done | Process/TTY layer moved to new `tools/attached_process.py` (238 lines); `background_tasks.py` 1021 → 805. Conductor rerun: ruff, format, basedpyright pass; pytest 2740 passed, 11 skipped, 1 deselected; no webapp change |
| review | quality 3 | No code-quality findings. | Fix-2 move verified identical to HEAD for all eight moved symbols; quality loop clean |
| verify | 1 | pass | ruff, format, basedpyright, lint, typecheck, docs:build pass; pytest 2740 passed, 11 skipped, 1 deselected; test:web 963/963; bundle no drift; live: groups, badges, order, expand 396→554→396, output view, panel Stop |
| release | 1 | release: stopped | PR #476 (commit `c4346eb3`, merge `7882b0de`), PR checks green; merge-commit Tests run 46756943186 failed `test_openai_request_turn_does_not_retry_insufficient_quota` (9317 fake sleeps of 1.0; likely a leaked `pbi-agent-bg-activity` ticker thread on the globally patched `time.sleep`, order-dependent, unconfirmed); Deploy Docs green; issue #475 closed by the merge, conductor posted the blocked comment |
| release | fix-forward | open | Human asked for a direct fix outside the pipeline: PR #477 (`fix/activity-ticker-thread-leak`) makes `ActivityTicker` wait on a stop event, `close()` stops it; 2 regression tests; local pytest 2742 passed. CI failure not reproduced locally |
| release | fix-forward | merged | PR #477 merged as `838717da` at the human's request (auto-merge). `master` has no required checks, so `gh pr merge --auto` merged at once while the PR `test` check was still running (`terminal-windows` passed). Tests run 46759328102 on the merge commit in progress at handoff; task stays `blocked` until it is green |
| release | fix-forward | green | Tests run 46759328102 and Deploy Docs on merge commit `838717da` passed; `master` green; human asked to mark the task done; issue #475 closed |
