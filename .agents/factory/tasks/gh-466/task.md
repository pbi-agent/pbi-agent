---
id: gh-466
type: build
type_reason: No labels; restores a removed tool, removes another, renames a tool group and re-adds a dependency (capability/refactor work, default build).
source: https://github.com/pbi-agent/pbi-agent/issues/466
risk: high
risk_triggers: dependencies (pyproject.toml, uv.lock for codetool-explore); factory design (.agents/** frontmatter); expected diff well over 15 files / 500 lines; possible provider and web API/settings touch points
stage: done
status: done
---
# Restore explore_workspace and remove read_image

## Goal
Bring back the `explore_workspace` tool as it worked just before PR #384 (commit `1eefdd99`): content search, path search, one-level list, text file read, image read. It replaces `read_image`, which is removed completely. The tool group is named `read` again (no `read-image` / `read_image` aliases), and skills load SKILL.md through `explore_workspace` again. Full requirements, context commits and scope: issue #466 (`gh issue view 466 --json body`).

## Acceptance criteria
1. The agent can search content, find files by partial name, list a directory, read a text file range (`start_line`/`limit`), and view an image (png, jpg, jpeg, webp, heic, heif), all with `explore_workspace`; arguments, defaults, limits, cursors, and workspace and outside-path behavior match the version just before `1eefdd99` (including `b7848dbd`, `b9a8ec38`, `fae616a9`).
2. An image read attaches the image to the model context the same way `read_image` did, and it still shows in the session image gallery.
3. `allowed_tools: read` enables `explore_workspace`. `allowed_tools: read-image` (and `read_image`) is rejected with a clear validation error for profiles, commands, sub-agents and CLI values.
4. No `read_image` tool is registered or advertised anywhere: providers, system prompt, settings UI, docs, CLI guides. Docs and guides list the `read` group and `explore_workspace`.
5. This repo's `.agents` commands and agents use `read` and pass frontmatter validation.
6. A skill scoped without shell still loads its SKILL.md (through `explore_workspace` read); no missing-shell warning appears.
7. Restored and updated tests pass, and the repo-level checks from `AGENTS.md` pass, including the rebuilt web bundle (Bun 1.4.4) if any webapp source changes.

Out of scope: restoring the custom web UI rendering of explore results (timeline / ToolResult compact views) and console display formatting (generic tool rendering is used); undoing other improvements since PR #384 (compressed prompt wording, session image gallery); migrating saved user configs.

Assumptions (from the issue): "as it was" = tool state just before `1eefdd99`, including outside-workspace path access from `b7848dbd`; restored prompt guidance follows the current compressed prompt style, not the old wording verbatim.

## Links
- Issue: https://github.com/pbi-agent/pbi-agent/issues/466
- Removal commit: `1eefdd99` (PR #384, closed #382); prior behavior commits `b7848dbd`, `b9a8ec38`, `fae616a9`; later prompt compression `a9c3f5bd`
- Memory: `.agents/memory/tools.md` (read_image, `allowed_tools`), `.agents/memory/runtime.md` (prompt assembly, skills)

## Environment notes (intake)
- Branch `master`, clean tree, in sync with origin/master (no unpushed commits).
- Conductor runs in Claude Code: stage agents are Agent-tool sub-agents told to follow `.agents/agents/<name>.md` and its referenced `.agents/commands/<cmd>.md`.
- Top rule from `MEMORY.md`: no migrations or backward-compat shims unless asked (matches the issue: no aliases, no config migration).
- Dirty file outside task scope (human request mid-task, 2026-11-28): `.agents/commands/factory.md` gained the per-stage model rule (planner on Fable, other stage agents on Opus). Not part of the gh-466 diff; whether it ships in the release PR is asked at the release gate.
- Stage agent models from the plan stage on: planner Fable, all others Opus (triage investigator ran on Fable before the instruction).
- Pre-existing test-isolation leak found during build (not caused by this task, out of scope): `tests/conftest.py` does not redirect `PBI_AGENT_AUTH_STORE_PATH`, so `uv run pytest` writes test tokens to the real `~/.pbi-agent/auth.json` (and a `sessions.db`). From here on conductor and stage agents run pytest with `HOME=<scratch>`; reported to the human as a follow-up.

## Human decisions
- Triage gate (2026-11-28): saved profiles in `~/.pbi-agent/config.json` that still list `read-image` keep the existing loader behavior (invalid profile silently dropped on load, `config.py` `profile.validate` → `None`). No loader change, no migration. The validation error applies to new or edited profiles, commands, sub-agents and CLI values.

## Stage files
- task: task.md
- triage: triage.md
- plan: plan.md
- build group 1: build-1.md
- build group 2: build-2.md
- build group 3: build-3.md
- build: build.md
- review: review-1.md
- quality: quality-1.md
- verify: verify.md
- release: release.md
- learn: learn.md

## Gate log
| stage | gate | decision | note |
| --- | --- | --- | --- |
| intake | always_run | auto_pass | type build (no labels, default), risk high (dependencies, .agents/**, diff size) |
| triage | approve | approved_unchanged | triage: proceed; no straight revert (181 commits drift), dep codetool-explore 0.7.1 available, gallery needs webapp edit + bundle rebuild; profile build / risk high unchanged; human decision: keep silent drop of saved profiles with `read-image` (no loader change) |
| plan | approve | approved_unchanged | plan: ready; 4 groups (Python, guides/docs, webapp+bundle, full validation+live); only tool module + its tests from history; stat() precheck kept; no compat for old `read_image` gallery entries; risk high unchanged |
| build | always_run | auto_pass | conductor reran ruff check, format --check, basedpyright 0 errors, full pytest 2714 passed/9 skipped, test:web 899, lint, typecheck, docs:build: green; diff 63 tracked files (+661/-705) + new tool/test/bundle files; type build, risk high unchanged; live check used a scripted mock model (no usable provider credentials found by worker) |
| verify | always_run | auto_pass | verify: pass; full validation green; real-provider CLI smoke (5 explore_workspace calls incl. image) + read-image rejection; all 7 AC confirmed |
| review | approve | approved_unchanged | human: Approve and release |
| release | approve | approved_unchanged | human: Approve and release; no unpushed base commits; `.agents/commands/factory.md` model-rule edit ships as a separate commit in the same PR (human choice) |
| learn | always_run | auto_pass | learn: 7 proposals (reported, not applied); ledger rows appended; no gate eligible for promotion |

## Stage log
| stage | round | result | note |
| --- | --- | --- | --- |
| build | group 1 (Python) | build: checks-pass | conductor reran ruff check, format --check, basedpyright 0 errors, full pytest 2713 passed/9 skipped; 30 tracked files + 2 new; docs-table test deferred to group 2 |
| build | group 2 (guides/docs) | build: checks-pass | conductor reran ruff check, format --check, pytest tests/cli/test_doc.py + explore tool tests (528 passed), docs:build, rg sweep clean (changelog left as history) |
| build | group 3 (webapp+bundle) | build: checks-pass | conductor reran test:web 899 passed, lint, typecheck, rg sweep clean; bundle rebuilt under Bun 1.4.4 (7 chunks replaced, index.html) |
| build | group 4 (integration) | build: checks-pass | no source edits; second Bun 1.4.4 build identical; live CLI + web check against mock model; all rejection paths shown |
| review | reviewer r1 | No findings. | tool matches `1eefdd99^` apart from 3 planned adaptations; 723 targeted tests passed; real-provider turns (Copilot claude-haiku-5.5): five explore_workspace calls incl. image, skill load without shell |
| review | code-quality r1 | No code-quality findings. | leftovers removed, no duplication; agent reviewers clean with no fix round |
| verify | validation+live | verify: pass | ruff, format, basedpyright, pytest 2714/9 skipped, test:web 899, lint, typecheck, docs:build, Bun 1.4.4 rebuild no drift; live Copilot claude-haiku-5.5 CLI turn |
| release | operator | release: shipped | PR #467 merged 61346f94 (task commit 4cd5f876 + factory.md commit d9d3628a); PR checks + post-merge CI green; #466 closed, one comment; operator removed a trailing blank line in `ToolResult.tsx` flagged by whitespace check |
