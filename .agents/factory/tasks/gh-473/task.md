---
id: gh-473
type: build
type_reason: No labels; wording "improve" a visual design (contrast, focus/hover states) is an enhancement, not wrong behavior against a documented rule. Default build.
source: https://github.com/pbi-agent/pbi-agent/issues/473
risk: normal
risk_triggers: none
stage: done
status: done
---
# Improve chat input contrast so it no longer looks disabled

## Goal
The chat input (composer) card in the session view reads as active and ready for typing at first glance, in every supported theme. It stands apart from the session background, the conversation area and neighbouring cards through background, border and/or elevation, has clear hover and focus states, a readable placeholder, and a disabled state that still looks different from the enabled one. Full text: issue #473 (`gh issue view 473 --json body`).

## Acceptance criteria
1. The enabled chat input card is visibly distinct from the session background and from other cards/panels (background, border and/or shadow), in light and dark themes.
2. WCAG AA holds in every supported theme: input text and placeholder at least 4.5:1 against the input background; the input boundary (border or equivalent edge against the adjacent surface) at least 3:1. Measured ratios are recorded.
3. The input has a clear hover state and a clear focus state (accent border or ring), both meeting 3:1 against adjacent surfaces.
4. Enabled and disabled states stay visually distinct; the disabled state still looks disabled.
5. The result is consistent with the rest of the interface: semantic Tailwind/shadcn tokens, no raw color utilities or manual dark-mode overrides (`AGENTS.md` Frontend UI Conventions).
6. Before and after screenshots (light and dark) are attached to the PR.

Out of scope: composer layout or behavior changes, restyling other inputs or cards beyond what shared tokens require, new themes.

## Links
- Issue: https://github.com/pbi-agent/pbi-agent/issues/473
- Frontend: `webapp/src/` (composer component, styles in `webapp/src/styles/`); tracked bundle `src/pbi_agent/web/static/app`

## Environment notes (intake)
- Branch `master`, clean tree, in sync with `origin/master` (no unpushed commits).
- Conductor runs in Claude Code: stage agents are Agent-tool sub-agents told to follow `.agents/agents/<name>.md` and its referenced `.agents/commands/<cmd>.md`.
- Issue has no screenshot; investigator captured the baseline on `master` in `baseline/`.
- Supported themes are light, dark and prism (three, per intake).

## Stage files
- task: task.md
- intake: intake.md (baseline screenshots not committed; nine are on the PR 474 comment)
- plan: plan.md
- build: build.md (after screenshots not committed; see the PR 474 comment)
- review: review-1.md, review-2.md
- fix: fix-1.md, fix-2.md
- quality: quality-1.md, quality-2.md
- verify: verify.md
- release: release.md
- learn: learn.md

## Gate log
| stage | gate | decision | note |
| --- | --- | --- | --- |
| intake | auto | auto_pass | `intake: proceed`; reproduced in light, dark, prism; type build and risk normal confirmed |
| plan | auto | auto_pass | `plan: ready`; one group, composer-only visuals plus narrow `InputGroup` dimming fix; no risk trigger |
| build | always_run | auto_pass | `build: checks-pass`; conductor reran checks; diff is 3 source files + 1 new test file + 15 bundle files, type build and risk normal confirmed |
| review | auto | auto_pass | reviewer clean in round 2, code-quality-reviewer clean in round 2; 2 fixes |
| verify | always_run | auto_pass | `verify: pass`; live check in light, dark, prism matches build.md; AC6 pending release |
| release | approve | approved_unchanged | Human approved at the single gate. Screenshots: human chose that the conductor attaches them to the PR by hand through Claude in Chrome; no images are committed |
| learn | always_run | auto_pass | `learn: 6 proposals`; ledger rows appended, MEMORY.md updated |

## Stage log
| stage | round | result | note |
| --- | --- | --- | --- |
| build | 1 | pass | Conductor rerun: lint, typecheck, `bunx bun@1.4.4 run web:build` (no drift), `ruff format --check` pass. `bun run test:web`: 6 runs, 4 pass (943/943); run 1 exited 1 with 943 passed plus one unhandled error (not captured); run 2 failed `SessionPage.test.tsx` "jumps to the linked line and shows markdown source until a tree pick" (scrollIntoView target, file preview). Neither recurred in 4 further runs; treated as flaky and unrelated to the composer diff, not verified on base. |
| review | reviewer 1 | findings: 1 | P3 weak `not.toHaveClass` assertions in `input-group.test.tsx`; behavior judged correct |
| review | fix 1 | fix: done | Test-only change; conductor rerun: test:web 943/943, lint, typecheck pass |
| review | reviewer 2 | No findings. | Reviewer loop clean |
| review | quality 1 | findings: 1 | Major: `showHoverBorder` duplicates the state-border conditions in `Composer.tsx` |
| review | fix 2 | fix: done | Single `inputStateBorder` in `Composer.tsx`, 2 new tests, bundle rebuilt (CSS hash unchanged); conductor rerun: test:web 945/945, lint, typecheck pass, rebuild shows no drift |
| review | quality 2 | No code-quality findings. | Precedence claim checked against `master` CSS; quality loop clean |
| verify | 1 | pass | test:web 945/945, lint, typecheck, bundle no drift, ruff, format, basedpyright pass; pytest 2711 passed, 1 failed (`test_main_run_with_session_id_uses_saved_session_directory`, temp-path case `/T/` vs `/t/`, no Python in diff) |
| release | 1 | release: shipped | PR #474 (commit `6308c3ce`, merge `4ef14250`); PR checks and merge-commit CI (Tests 46744127937, Deploy Docs) green; issue #473 closed with one comment; conductor posted the screenshots comment on the PR through Claude in Chrome (9 images) |
