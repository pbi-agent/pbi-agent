---
id: gh-470
type: build
type_reason: No labels; new composer capability (feature request), default build.
source: https://github.com/pbi-agent/pbi-agent/issues/470
risk: high
risk_triggers: configurable limit likely touches web API contracts or settings (routes, schemas, `webapp/src/api.ts`, `webapp/src/types.ts`); message send path may change; expected diff near 15 files / 500 lines (to be confirmed by intake)
stage: release
status: running
---
# Convert pasted text over 100 characters into a snippet

## Goal
In the web chat composer, a paste longer than a limit (default 100 characters) becomes a dedicated snippet shown as a chip/card above the input instead of inline text. The snippet content is sent with the message. Full request: issue #470 (`gh issue view 470 --json body`).

## Acceptance criteria
1. Pasting text longer than 100 characters creates a snippet (chip/card above the input) instead of inserting inline text; the input stays clean.
2. Pasting text of 100 characters or less behaves as it does today.
3. `Ctrl+Shift+V` / `Cmd+Shift+V` pastes the full text inline, regardless of length.
4. A snippet card shows a short preview (first line or first N characters) and its size (characters/lines); the user can open/expand it to view it and remove it.
5. On send, the snippet content is included in the message sent to the agent.
6. The limit is configurable (settings or config file), with a documented default of 100.
7. Multiple snippets work in a single message.

Optional in the issue (not acceptance criteria; intake/plan decide): editing a snippet in the expanded view; converting a snippet back to inline text.

## Links
- Issue: https://github.com/pbi-agent/pbi-agent/issues/470
- Memory: `.agents/memory/web.md` (composer, API contracts, timeline)

## Environment notes (intake)
- Branch `master`, clean tree, in sync with origin/master (no unpushed commits). No merge or rebase in progress.
- Conductor runs in Claude Code: stage agents are Agent-tool sub-agents told to follow `.agents/agents/<name>.md` and its referenced `.agents/commands/<cmd>.md`. Planner on Fable, other stage agents on Opus.
- Top rule from `MEMORY.md`: no migrations or backward-compat shims unless asked.
- Known test-isolation leak (from gh-466): run `uv run pytest` with `HOME=<scratch dir>` so tests do not write to the real `~/.pbi-agent/`.

## Human decisions
- Mid-build (2026-11-30), verbatim: "the plan is too complicated, i was thinking in more simple solution by simply formatting user input on frontend without any backend edit, stop current builder and evaluate this solution". Build stopped after group A; conductor evaluated the frontend-only option and waits for the human's go-ahead before replanning (`plan-2.md`). Group A backend edits are still in the working tree and are to be reverted on replan.
- Go-ahead (2026-11-30), verbatim: "mainly this is for UX/UI + clear separation between context pasted and user input , put context in dedicated xml tag and format it in front, we dont need to do anything in backend". Hard constraints for the replan: no backend edit (nothing under `src/pbi_agent/`, no Python tests, no API types); pasted context goes in a dedicated XML tag in the sent text; the frontend formats it (composer cards and timeline rendering). Conductor's reading: keep the scope minimal, limit stored in the browser (`localStorage`, default 100), drop the extras (draft persistence, restore/queued-edit rehydration, dedicated Settings tab). Group A backend edits reverted with `git checkout`.

## Stage files
- task: task.md
- intake: intake.md
- plan: plan-2.md (current; plan.md superseded)
- build group A: build-A.md (backend; reverted; record reconstructed by conductor after the original file was lost)
- build: build.md
- review round 1: review-1.md
- fix 1: fix-1.md
- review round 2: review-2.md
- quality round 1: quality-1.md
- fix 2: fix-2.md
- quality round 2: quality-2.md
- verify: verify.md

## Gate log
| stage | gate | decision | note |
| --- | --- | --- | --- |
| intake | auto | auto_pass | intake: proceed; not a duplicate, base paste handler only handles images (reproduced); reply snippets (#362) are the precedent (composer state, XML merge on send, timeline cards), no API change needed for send; limit setting = server `WebConfig` field (API touch) or localStorage, planner decides; no human-blocking unknowns; type build, risk high unchanged |
| plan | auto | auto_pass | plan: ready; 4 groups (A backend setting + API, B snippet lib/card/composer/timeline, C settings UI, D docs + bundle); limit = server `web.paste_snippet_threshold` (default 100, 0 off) with new PUT route + Settings "Composer" tab; `<pasted_text index="n">` blocks after typed text; bypass via keydown timestamp; view/remove/insert-inline, no edit; all 7 AC mapped to tests; risk high unchanged (web API contract, ~22 files) |
| build | always_run | auto_pass | build: checks-pass; conductor reran test:web 933 passed, lint, typecheck, docs:build, ruff format --check, git diff --check: green; diff = 8 edited + 3 new frontend/docs files (~450 lines) + rebuilt bundle; no Python, `api.ts`, `types.ts` or generated types touched; type build unchanged, no risk trigger in the real diff but risk stays high (only raises) |
| review | auto | auto_pass | reviewer clean in round 2 (1 finding fixed: KeyV layout bypass), code-quality clean in round 2 (1 finding fixed: `hasSnippets`/`buildMessageText` dedupe); 2 fix rounds |
| verify | always_run | auto_pass | verify: pass; pytest, ruff, format, basedpyright, test:web 934, lint, typecheck, docs:build green; Bun 1.4.4 rebuild no drift; live Chromium check on scratch server 7437 confirmed all 7 AC |
| release | approve | approved_unchanged | human: Approve and release; no unpushed base commits |

## Stage log
| stage | round | result | note |
| --- | --- | --- | --- |
| build | group A (backend/API) | build: checks-pass | conductor reran group pytest, ruff check, format --check, basedpyright: green; 7 tracked files; then stopped by human request for a simpler frontend-only solution |
| plan | rerun 1 | plan: ready | step back from build on human direction; plan-2.md: frontend-only, one group, 11 hand-written files + bundle; `<pasted_text index="n">` after typed text; composer cards + read-only timeline cards with dialog; limit in `localStorage` `pbi-agent.paste-snippet-limit` (default 100, 0 off) edited in Settings > Appearance; dropped draft persistence, rehydration, insert-inline, editing; all 7 AC mapped to Vitest cases; risk stays high (only raises) |
| build | plan-2 single group | build: checks-pass | worker live check: scratch server + headless Chromium (Ctrl+V card, 100-char inline, Ctrl+Shift+V inline, send payload has both blocks); two extras beyond plan (trailing newline not counted as a line; focus returns to input after remove). `plan.md` and `build-A.md` went missing from the task folder during this run (cause not established): `plan.md` recovered from a dangling git blob, `build-A.md` reconstructed |
| review | reviewer r1 | findings: 1 | P3: Ctrl/Cmd+Shift+V detected only via `event.key`, fails on non-Latin layouts (AC3); fix = also accept `event.code === "KeyV"`; otherwise patch correct, frontend-only confirmed |
| review | fix 1 | fix: done | bypass also accepts `event.code === "KeyV"` + test; bundle rebuilt (Bun 1.4.4); conductor reran test:web 934 passed, lint, typecheck, git diff --check: green. Fixer note: review-1's claim that `SessionPage.tsx` already checks `KeyV` is wrong (no such code); finding itself valid |
| review | reviewer r2 | No findings. | review-1 finding fixed; bundle consistent; frontend-only confirmed; 228 targeted tests passed |
| review | code-quality r1 | findings: 1 | `Composer.tsx`: snippet-presence check repeated in 4 places, serialize chain repeated in both send paths, `hasReplySnippets` prop now misnamed; fix = one `hasSnippets` value, one `buildMessageText` helper, rename prop |
| review | fix 2 | fix: done | `hasSnippets` + `buildMessageText` in `Composer.tsx`, prop renamed in `ComposerActions.tsx`; bundle rebuilt (Bun 1.4.4); conductor reran test:web 934 passed, lint, typecheck, git diff --check: green |
| review | code-quality r2 | No code-quality findings. | quality-1 finding fixed; new files follow reply-snippet pattern without duplication |
| verify | validation+live | verify: pass | fixtures rebuilt by conductor (scratchpad was cleared by a session restart); Cmd+Shift+V / Safari not checked |
