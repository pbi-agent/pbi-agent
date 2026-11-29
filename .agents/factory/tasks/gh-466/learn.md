# Retrospective Report: gh-466 (restore `explore_workspace`, remove `read_image`)

## Outcome
validated win: PR #467 merged (`61346f94`), PR checks and all four post-merge CI runs are green, every acceptance criterion was confirmed. Both agent reviewers were clean on round 1, so there was no fix round, and all four gates were `approved_unchanged`. One gap remains: the web gallery (criterion 2, frontend half) was checked live only against a scripted mock model.

## Evidence from Trace
The conductor ran in Claude Code (`task.md` Environment notes), so `~/.pbi-agent/sessions.db` has no conductor trace. This report relies on the task folder, plus read-only checks of the repo and `~/.pbi-agent/` file times.

- **Plan quality paid off.**
  - `plan.md` took only two blobs from history (the tool module and its tests). It settled all 7 triage unknowns as numbered decisions and gave each group its checks.
  - The reviewer confirmed that the tool differs from `1eefdd99^` only by the 3 planned adaptations. Neither reviewer had findings, and the Stage log has no `fix-N`.
- **A plan claim about tests was wrong.**
  - `plan.md` Group 3 says `SessionTimeline.test.tsx gallery tests use label/tool name explore_workspace ...` and to "drop the `read_image` card assertions ("Inspect image", "Ready for model context")".
  - `build-3.md` Deviations says no `SessionTimeline.test.tsx` test used `inspectedImages` (gallery coverage lived only in `ToolImageGallery.test.tsx`), and no test asserted "Ready for model context". The worker added the missing gallery test, so no harm was done this time.
- **A plan command did not work as written.** `build-1.md` Deviations: `rg ... src/pbi_agent --glob '!web/static/**' --glob '!cli/guides/**'` did not exclude those folders. The worker filtered with `grep -v` instead.
- **The worker substituted a mock model without escalating.**
  - `build.md` Deviations says "No real provider credentials exist on this machine: `~/.pbi-agent/config.json` is absent". The worker drove the CLI and web checks with a scripted Chat Completions mock (`scratchpad/live/mock_chat.py`).
  - The Gate log build row records this as a plain `auto_pass` note.
  - `review-1.md` then ran real turns with a "user-provided `worker-nano` profile" (Copilot, claude-haiku-5.5), and `verify.md` used it too. Today `~/.pbi-agent/config.json` exists with mtime 23:44, after the mock run (23:36) and before the reviewer's `real-run.txt` (23:46).
  - The folder does not record who supplied the profile, or when (inferred: the human, between build and review).
  - `verify.md` Limits: "The web gallery was shown live only with a scripted mock model". Verify ran a CLI smoke check, which is correct under the current rule because no `fix-N` changed source. So the only real-model check of the web surface never happened.
- **The tests leak into the real home directory.**
  - `build.md` "Unrelated finding": `uv run pytest` rewrites the real `~/.pbi-agent/auth.json`. `tests/conftest.py` isolates `PBI_AGENT_INTERNAL_CONFIG_PATH`, `PBI_AGENT_SESSION_DB_PATH`, the title/STT model dirs and web uploads, but not `PBI_AGENT_AUTH_STORE_PATH`.
  - The read-only check in this stage also shows that the following paths are built from `Path.home()` and are not isolated in `conftest.py`:
    - `src/pbi_agent/extensions.py:22` (`EXTENSION_CACHE_ROOT`);
    - `hooks/trust.py:11`;
    - `hooks/discovery.py:21`;
    - `tools/raw_output.py:24`;
    - `models/messages.py:38`.
  - The conductor switched to `HOME=<scratch>` for verify. `MEMORY.md` already records the trap.
- **Whitespace was caught only at commit.**
  - `release.md` Notes: `git diff --cached --check` flagged a trailing blank line at EOF in `ToolResult.tsx`, left by removing `formatBytes`. The operator removed it after verify, which was a source edit after the pre-commit check.
  - eslint, ruff and the build checks do not catch it. Only `commit.md` step 1 runs `--check`.
- **The push had no credentials.** `release.md` Notes: `git push` over HTTPS had no credential helper. The operator improvised `-c credential.helper='!gh auth git-credential'`, with no config change.
- **A human edit landed mid-task.**
  - The per-stage model rule in `.agents/commands/factory.md` was edited during the task. It was recorded as an unrelated dirty file in `task.md`, carried as ` M` through every build group, and the conductor asked about it ad hoc at the release gate. It shipped as a separate commit (`d9d3628a`).
  - `factory.md` Intake has a scripted scope question only for unpushed base commits, not for uncommitted files outside the task.

## Where the Workflow Broke Down
1. **Live-check evidence.** The worker turned "no credentials found" into silently using a mock. Credentials appeared one stage later, and nothing sent the mocked web surface back for a real-model check. Verify's "smoke only when no fix" rule was right for unchanged source, but did not account for mocked evidence.
2. **Plan grounding.** The plan asserted that tests exist and gave a sweep command, and neither was run against base. Both cost worker deviation time. If the worker had followed the plan literally, it would have looked for tests that do not exist.
3. **The test suite is not hermetic.** Every full `uv run pytest` by any agent can overwrite the user's real OAuth sessions. Today the workaround lives only in memory.
4. **The checks run late.**
   - The whitespace check exists only at commit, so a fix landed after verify.
   - Push authentication was improvised at release.
5. **Scope of mid-task edits.** The conductor handled it well, but the handling was improvised. `factory.md` has no scripted path for it.

## Customization Diagnosis
- Live-check credentials and mock evidence: these are factory routing and evidence rules, so they belong in `.agents/commands/factory.md`. The mechanics (how to find profiles, how to run a mock) are reusable outside factory, so they go in the `verify` skill.
- Ungrounded plan claims: this is a planner-method rule, so `.agents/commands/plan.md` PHASE 1 ("Ground in the environment") is the most precise place.
- Test hermeticity: this is a repo-wide testing convention, so it goes in `AGENTS.md` Testing Conventions. The code fix itself (`tests/conftest.py`) is product work. It is listed as a follow-up, not as a proposal.
- Whitespace check: the profile checks decide what "build passes" means, so it goes in `.agents/factory/profiles.md` Checks.
- Push credential fallback: a Commit Mode step, so `.agents/commands/commit.md` step 2.
- Mid-task out-of-scope edits: a factory intake and release-gate rule, so `.agents/commands/factory.md`, next to the existing unpushed-commits rule.

## Recommended Changes

### 1. Decide the live-check provider once, and do not let mock evidence end at build
- **Target layer:** command (`.agents/commands/factory.md`, Intake, UI and CLI evidence, and Verify stage notes)
- **Change:**
  - At intake the conductor records in `task.md` `## Environment notes` a `live_check_profile`: a saved profile id (from `uv run pbi-agent config profiles list`), or `none`.
  - It passes that profile to triage, build and verify prompts.
  - A stage agent that cannot use it reports the fact as a deviation. It does not substitute a mock silently.
  - Mock-model evidence counts for the runtime and UI path only. If a stage used a mock and a real profile is available by verify, verify re-drives each mocked surface with one real turn, even when no `fix-N` changed source.
- **Why:**
  - `build.md` concluded "no credentials" and mocked the CLI and web turns.
  - `review-1.md` and `verify.md` used a real profile one stage later.
  - `verify.md` Limits leaves the web gallery unchecked with a real model.
- **Expected effect on next rep:**
  - Reliability: real-model evidence for every live surface.
  - Speed: no per-stage credential hunting.
  - The worker no longer changes evidence quality on its own.

### 2. `verify` skill: find profiles first, mock only as a last resort
- **Target layer:** skill (`.agents/skills/verify/SKILL.md`, Launch section and Gotchas)
- **Change:** Add a "Model for live turns" subsection:
  1. List profiles with `uv run pbi-agent config profiles list`. Prefer the one the prompt names, and pass it as `--profile-id <id>`.
  2. If none exists, say so to the caller before mocking.
  3. A mock is an OpenAI-compatible Chat Completions server, configured as a `generic` provider in a scratch config. Set the scratch triple `PBI_AGENT_INTERNAL_CONFIG_PATH`, `PBI_AGENT_AUTH_STORE_PATH` and `PBI_AGENT_SESSION_DB_PATH`, and log request bodies.
  4. Label mock evidence as such in the stage file.
- **Why:**
  - The worker checked `~/.pbi-agent/config.json` and env vars only, and invented the mock recipe from scratch.
  - `build.md` Think-ahead asks for the mock to be reused.
  - The skill's only line on the subject is "Profiles come from `~/.pbi-agent/config.json`".
- **Expected effect on next rep:** One standard way to pick a live model under both runtimes. When a mock is used, it is a recorded and isolated choice.

### 3. Ground every "existing X" claim and every check command in the plan
- **Target layer:** command (`.agents/commands/plan.md`, PHASE 1 "Ground in the environment")
- **Change:** Add a bullet (draft below):
  - when the plan tells a builder to update, rename or drop existing tests or assertions, it names them with `file:line` or the test name;
  - every check or sweep command in the plan has been run once on base, and its expected output is written next to it.
- **Why:** `plan.md` Group 3 named gallery tests and assertions in `SessionTimeline.test.tsx` that did not exist (`build-3.md`). Its group 1 `rg --glob` sweep did not exclude the paths it meant to exclude (`build-1.md`).
- **Expected effect on next rep:** Fewer worker deviations. A builder that follows the plan literally does not hunt for missing tests and does not misread a sweep result.

### 4. Make test isolation of `~/.pbi-agent` a repo rule
- **Target layer:** `AGENTS.md` (Testing Conventions)
- **Change:**
  - Add: "Tests must never read or write the real `~/.pbi-agent/`."
  - Every persistent path under it needs an env override or a patchable module attribute, plus an autouse isolation fixture in `tests/conftest.py`.
  - Until the auth store is isolated, run `uv run pytest` with `HOME=<scratch>`.
- **Why:**
  - `build.md` saw the real `auth.json` overwritten with fixture tokens, which could destroy a user's OAuth sessions.
  - Five more `Path.home()` paths are not isolated (see Evidence).
  - The workaround lives only in `MEMORY.md`, so a non-factory session that skips memory still runs the leaking suite.
- **Expected effect on next rep:** New persistent paths come with isolation, and the workaround is visible to every agent until the follow-up fix lands.

### 5. Add a whitespace check to every profile
- **Target layer:** factory profile (`.agents/factory/profiles.md`, Checks)
- **Change:** Extend "Every profile also runs the surface validation from `AGENTS.md`" with: "plus `git diff --check` on the working tree (and a whitespace check for new untracked files), rerun by the conductor with the other build and fix checks".
- **Why:**
  - The trailing blank line in `ToolResult.tsx` passed lint, the build checks, review and verify.
  - It was fixed by the operator after verify (`release.md` Notes), which breaks "any source change after verify reruns verify".
- **Expected effect on next rep:** Release commits exactly what verify checked, with no late whitespace edits.

### 6. Script the scope decision for out-of-scope edits made during the task
- **Target layer:** command (`.agents/commands/factory.md`, Intake stage note and release gate)
- **Change:**
  - Treat uncommitted changes outside task scope that appear or change during the task (for example a human edit to `.agents/**`) like unpushed base commits.
  - List them under `## Environment notes`, and keep them out of stage diffs and task-scoped paths.
  - At the release gate, ask the existing second question with the options `Ship them as separate commits in this PR`, `Leave them uncommitted`, `Stop`.
  - Pass the choice to `operator` verbatim.
- **Why:**
  - The `factory.md` model-rule edit was carried as ` M` through four build groups, review and verify. The conductor asked about it ad hoc, and it shipped as `d9d3628a` because the human chose that.
  - It worked, but only through improvisation. The unpushed-commit rule (from gh-449) already defines the right shape.
- **Expected effect on next rep:** The same question every time. No risk of an operator staging, or silently dropping, a human's in-flight edit.

### 7. Push fallback through `gh` credentials
- **Target layer:** command (`.agents/commands/commit.md`, step 2 Push)
- **Change:** Add: "If `git push` fails on HTTPS authentication and `gh auth status` is logged in, retry once with `git -c credential.helper='!gh auth git-credential' push -u origin HEAD`. Do not change git config. Report it on the branch line."
- **Why:** `release.md` Notes shows that the operator had to invent this. Otherwise the run would have stopped as "environmental" and been set to `blocked`.
- **Expected effect on next rep:** The release does not stall on a machine with only `gh` auth, and the workaround is documented and does not mutate config.

## Prompt / Skill / Command Mutations

**`factory.md`, Intake stage note: append:**
```markdown
Record `live_check_profile` under `## Environment notes`: a saved profile id that live checks may use (`uv run pbi-agent config profiles list`; ask the human in the intake `ask_user` batch if several exist or none is obvious), or `none`. Pass it to every triage, build and verify prompt that needs a live turn. Also list uncommitted files outside task scope (now or when they appear mid-task); at the release gate they get the same second question as unpushed commits, with options `Ship them as separate commits in this PR`, `Leave them uncommitted`, `Stop`.
```

**`factory.md`, UI and CLI evidence note: append:**
```markdown
A stage agent that cannot use `live_check_profile` reports it as a deviation; it may still run a mock model, labeled as such, but must not present mock turns as model evidence.
```

**`factory.md`, Verify stage note: replace the smoke-check sentence with:**
```markdown
For web or CLI behavior, run the `verify` skill live: if no `fix-N` changed source since the live check in `build.md` and that check used a real model, a smoke check of the primary acceptance criterion with the build fixtures; if any earlier live check used a mock and a real profile is now available, re-drive each mocked surface with one real turn; otherwise the full check.
```

**`verify/SKILL.md`, new subsection under Launch:**
```markdown
### Model for live turns
- List saved profiles: `uv run pbi-agent config profiles list`. Use the one the caller names via `--profile-id <id>` (CLI) or `web.active_profile_id` (web). Absence of `*_API_KEY` env vars does not mean no credentials: OAuth providers (Copilot, ChatGPT) live in `~/.pbi-agent/auth.json`.
- No usable profile: tell the caller before mocking. A mock is a local OpenAI-compatible Chat Completions server configured as a `generic` provider in a scratch config; set `PBI_AGENT_INTERNAL_CONFIG_PATH`, `PBI_AGENT_AUTH_STORE_PATH` and `PBI_AGENT_SESSION_DB_PATH` to scratch files and log request bodies. Mock turns prove the runtime and UI path, not model behavior; label them so in the stage file.
```

**`plan.md` command, PHASE 1: add bullet:**
```markdown
* Every "existing" artifact the plan tells a builder to change (tests, assertions, fixtures, helpers) is named with `file:line` or test name, found by search on base. Every check or sweep command in the plan has been run once on base, with its expected output noted next to it (e.g. `rg` globs: confirm the exclusion actually applies to the chosen search root).
```

**`AGENTS.md`, Testing Conventions: add:**
```markdown
- Tests must never read or write the real `~/.pbi-agent/`. Every persistent path under it needs an env override or patchable module attribute plus an autouse isolation fixture in `tests/conftest.py`. Until `PBI_AGENT_AUTH_STORE_PATH` (and the other `Path.home()` constants) are isolated there, run `uv run pytest` with `HOME=<scratch>`.
```

**`profiles.md`, Checks: replace the first sentence with:**
```markdown
Every profile also runs the surface validation from `AGENTS.md` (Python, frontend, docs) for the surfaces it touched, plus `git diff --check` on the working tree and a trailing-whitespace / EOF-blank-line check of new untracked files; the conductor reruns them with the other build and fix checks.
```

**`commit.md`, step 2: append:**
```markdown
   - If the push fails on HTTPS authentication and `gh auth status` is logged in, retry once with `git -c credential.helper='!gh auth git-credential' push -u origin HEAD`. Never change git config.
```

Follow-up, not a factory proposal: open a `bug_fix` task to make `tests/conftest.py` hermetic. Isolate `PBI_AGENT_AUTH_STORE_PATH`, and patch or override `EXTENSION_CACHE_ROOT`, `DEFAULT_HOOK_STATE_PATH`, `GLOBAL_HOOK_CONFIG_PATH`, the raw-output dir and the user model catalog path. Module-level `Path.home()` constants are computed at import, so a per-test `HOME` monkeypatch does not reach them. Add a guard test that fails if any test touches the real `~/.pbi-agent`.

Gate promotion: no profile and stage has reached 5 consecutive `approved_unchanged` rows. `build` triage, plan, review and release have 2 each (gh-449, gh-466), and `bug_fix` review and release have 2 each. Nothing is eligible.

## Next Rep
1. **Intake.** Record `live_check_profile`, unpushed commits and out-of-scope dirty files. Queue the release-gate scope question.
2. **Plan.** Name every existing test to change by `file:line`. Dry-run each sweep and check command on base. Keep this task's pattern of "take only the blobs that did not drift, with numbered decisions": it produced a zero-finding review.
3. **Build.**
   - Workers run pytest with `HOME=<scratch>`, run live turns with `live_check_profile`, and report any mock as a deviation.
   - The conductor reruns `git diff --check` with the other checks.
4. **Review.** Reuse `build.md` evidence. Real-model checks only for doubted claims.
5. **Verify.** Run the full validation, then real-model re-drives for any surface that was mocked, then a smoke check of the rest.
6. **Release.** Use the `gh` credential fallback if HTTPS push fails. No source edits after verify should be needed.
7. **Optional.** Add the model used to each Stage log note (e.g. `planner (Fable)`), so later retrospectives can judge the new per-stage model rule.

## Memory candidates
- Live checks: saved profile `worker-nano` (GitHub Copilot, claude-haiku-5.5) works for tiny real CLI turns (`pbi-agent --profile-id worker-nano run ...`). Absence of API-key env vars does not mean no credentials: Copilot and ChatGPT OAuth live in `~/.pbi-agent/auth.json`. [verified 2026-11-28, `review-1.md` / `verify.md`]
- `conftest.py` also leaves these `Path.home()` paths unisolated, besides the auth store already in `MEMORY.md`: `extensions.py` `EXTENSION_CACHE_ROOT`, `hooks/trust.py`, `hooks/discovery.py`, `tools/raw_output.py`, `models/messages.py` user catalog. They are import-time constants, so `HOME=<scratch>` must be set before the pytest process starts. [verified 2026-11-29, read-only grep]
- Pushing on this machine needs `git -c credential.helper='!gh auth git-credential' push`: no stored git HTTPS credentials, while `gh` is authenticated. [verified 2026-11-28, `release.md`]
- `rg` trap: with search root `src/pbi_agent`, `--glob '!web/static/**'` did not exclude `src/pbi_agent/web/static/`. Check exclusions on base, or filter with `grep -v`. [verified 2026-11-28, `build-1.md`]
- Removing the last helper in a TSX file can leave a trailing blank line at EOF that lint does not flag. Only `git diff --check` catches it. [verified 2026-11-28, `release.md`]

## Verdict
learn: 7 proposals
