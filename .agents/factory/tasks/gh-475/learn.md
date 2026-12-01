# Retrospective Report — gh-475

## Outcome
**Partial.** The feature shipped (PR #476 merged as `7882b0de`, issue #475 closed, verify passed on all 11 acceptance criteria, and the human approved at the gate without changes). But the Tests run on the merge commit failed, so `master` is red and the task is `blocked`. The pipeline did not close the loop: release requires CI on the merge commit to be green.

Trace note: the conductor ran in Claude Code, not under the pbi-agent runtime, so the session DB has no run chain for this task. Everything below comes from the task folder and the repo.

## Evidence from Trace
- `release.md`: PR checks run 46755370648 passed (`test` 8m29s). Merge-commit Tests run 46756943186 failed on `tests/test_openai_provider.py::test_openai_request_turn_does_not_retry_insufficient_quota` (`assert [1.0, 1.0, ...] == []`, 9317 extra items of `1.0`). With `-x` the suite stopped at 1 failed, 1467 passed. The test file is not in the diff.
- `src/pbi_agent/tools/foreground_tasks.py` (`ActivityTicker._run`) loops on `time.sleep(self._interval)` (default 1.0) in a daemon thread named `pbi-agent-bg-activity`. It exits only when `running_tasks()` returns empty. Nothing stops or joins it; `BackgroundTaskManager.close()` only makes `_running_tasks()` return `[]` on the thread's next tick.
- The failing test patches `pbi_agent.providers.openai_provider.time.sleep` with a string target. That replaces the attribute on the shared `time` module, so every thread in the process uses the fake for as long as the patch is active. A ticker still alive from an earlier test then spins and fills the fake's `sleeps` list. This fits the 9317 values of `1.0`. Six other test files in `tests/` use the same `"<module>.time.sleep"` pattern.
- The local full suite passed 4 times: build, fix-1, fix-2 and verify, each `2740 passed, 11 skipped, 1 deselected`. The PR CI run passed too. The failure depends on order and timing, and no stage was set up to catch that.
- `review-1.md` reported `No findings.`. It checked "ticker and the registry take the manager lock without nesting", which covers lock order, but it did not check thread lifetime, how the thread stops, or how tests clean it up. `plan.md` specified a "lazy daemon thread … exits when nothing runs" with a test-only interval override, but no stop path on `close()` and no test-cleanup rule. No reviewer, command or AGENTS.md rule mentions threads, timers or test isolation (grep of `.agents/commands/review.md`, `.agents/agents/reviewer.md`, `.agents/agents/worker.md` and AGENTS.md found nothing).
- Code quality took 3 rounds and 2 fixes, all about file size or structure:
  - quality-1: `background_tasks.py` went from 858 to 1061 lines, plus duck-typed probes in `shell.py` and expand state spread across `SessionPage`.
  - quality-2: still 1021 lines.
  - quality-3: clean after `attached_process.py` was split out (805 lines).

  `plan.md` put the registry and the ticker into the already 858-line `background_tasks.py`. Neither the plan command nor the planner agent mentions the 1000-line rule that `code-quality-review.md:64,95` enforces. Each round cost a fixer run, a conductor validation rerun (full pytest; full frontend checks plus a bundle rebuild in fix-1) and a reviewer run.
- `verify.md`: AC6 ("Show more" after more than 10 finished rows), AC5 (a running row moving up on new output), Stop on a running foreground row, and a foreground row under Running were "not exercised live (unit tests only)". Making them live needs many tasks or concurrent output, which costs paid model turns. The verify skill has no way to seed panel state without a model.
- The release gate summary was `approved_unchanged`. The human approved without knowing about the thread-lifecycle risk, because no stage surfaced it.

## Where the Workflow Broke Down
1. **Thread lifecycle and test isolation went unchecked.** A new long-lived background thread passed plan, review, code quality and verify without anyone asking how it stops, whether `close()` stops it, or whether it depends on global `time.sleep`. Running the suite again in the same order cannot catch a timing leak, so all four green local runs gave false confidence.
2. **The response to a red merge commit is thin.** The factory command says "CI on `master` red after merge: set `blocked`, report failing run". It does not say to classify the failure (rerun the failed job, reproduce locally by pairing the touched test files with the failing file) or to open a fix-forward task. The operator's root cause stays "likely … unconfirmed", and `master` stays red until a human acts.
3. **The planner ignores the file-size budget.** Two of the three quality rounds fixed a structure problem the plan created. Putting new components in new modules at plan time would have avoided both.
4. **Live verification of UI behaviour that needs volume has no recipe.** Pagination and reordering were accepted on unit tests alone.

## Customization Diagnosis
- Thread lifecycle missed in review → **command** (`.agents/commands/review.md`). This is a gap in what the review stage checks, so the fix belongs in the review stage's framing, not in the reviewer agent across all its stages.
- Global `time.sleep` patching and thread-leak hazard → **AGENTS.md** (Testing Conventions and Key Constraints). This is a repo rule that every session writing threads or tests needs.
- Leak detection → **tests/tooling** (`tests/conftest.py`). A fixture catches the leak deterministically; prose rules alone do not. This target was allowed by the conductor brief; it needs its own task because it is a project change.
- Merge-commit red handling → **command** (`.agents/commands/factory.md`, Routing on failure).
- Plan placing code into near-limit files → **command** (`.agents/commands/plan.md`).
- Volume-dependent live checks → **skill** (`.agents/skills/verify/SKILL.md`).
- No profile gate failed. Risk was correctly `high` and the human gate ran. A new risk trigger would not have caught this, so `profiles.md` is not the right layer.

## Recommended Changes

### 1. Review command: thread and timer lifecycle check
- **Target layer:** command (`.agents/commands/review.md`)
- **Change:** Add a mandatory check. When the diff adds `threading.Thread`, `threading.Timer`, an executor, an asyncio task or any polling loop, the reviewer must confirm three things, and report a gap as a finding:
  - a deterministic stop path: an owner `close()`/`stop()` that signals the thread with an Event and joins it with a timeout;
  - the wait uses `Event.wait(interval)`, not `time.sleep`;
  - every test that starts the thread closes its owner in `finally` or a fixture.
- **Why:** review-1 checked lock nesting on exactly this ticker and passed it. Its stop path was "exit on next tick when nothing runs", with no stop on close and with `time.sleep`.
- **Expected effect on next rep:** The ticker finding is raised in review round 1, before merge. Reliability goes up; time cost is one extra check in review.

### 2. AGENTS.md: thread and sleep-patching conventions
- **Target layer:** `AGENTS.md`
- **Change:** Add under Testing Conventions (text in Mutations below): background threads wait on `threading.Event` and are stopped and joined by their owner's `close()`. Tests close every manager or registry that can start a thread. Patching `"<module>.time.sleep"` replaces `time.sleep` for the whole process, so prefer a module-level seam (`_sleep = time.sleep`, then patch `<module>._sleep`) for new code.
- **Why:** Seven test files use the global-patch pattern. Any future background thread that calls `time.sleep` can break them depending on test order. The planner and worker had no rule pointing at this.
- **Expected effect on next rep:** Planner and worker design a stoppable thread from the start, and new retry code stops exposing a shared global.

### 3. Tests/tooling: autouse thread-leak guard
- **Target layer:** tests/tooling (`tests/conftest.py`; run as its own factory task, since it is a project change)
- **Change:** Add an autouse fixture that records `threading.enumerate()` before each test. After the test it fails if a new thread whose name starts with `pbi-agent-` is still alive after a short join grace period (about 1 s total). An allowlist covers intentional session-scoped threads.
- **Why:** Order and timing leaks cannot be found by running the suite again. This fixture would have failed the ticker tests deterministically at build time, in the leaking test itself rather than in an unrelated provider test on `master`.
- **Expected effect on next rep:** Leaks become a local, deterministic, attributable failure in build or fix, never a red merge commit.

### 4. Factory command: classify a red merge commit and fix forward
- **Target layer:** command (`.agents/commands/factory.md`, Routing on failure and Release stage note)
- **Change:** When CI on the merge commit is red, the conductor (or operator) takes three steps before setting `blocked`:
  1. Run `gh run rerun <id> --failed` once and record the result.
  2. Try a local reproduction by running the touched test files together with the failing test file in CI order (for example `HOME=<scratch> uv run pytest tests/test_background_tasks.py tests/test_shell_tool.py tests/test_openai_provider.py`), and record the output.
  3. If the cause is in the task's diff, propose a follow-up fix-forward task id in the handoff and the blocked issue comment. A new `/factory` run uses `release.md` as the failing evidence.

  Record the classification (`flaky-unrelated`, `order-dependent-from-diff` or `deterministic`) in `release.md`.
- **Why:** `release.md` ends with an "unconfirmed" cause and no next step beyond blocking, while `master` stays red.
- **Expected effect on next rep:** Less wall-clock time with `master` red, and the root cause is confirmed instead of guessed.

### 5. Plan command: file-size budget at plan time
- **Target layer:** command (`.agents/commands/plan.md`)
- **Change:** For each file the plan adds code to, record its current line count and the estimated growth. When a file would cross 1000 lines (the code-quality rule in `code-quality-review.md`), plan a new module for the new component instead. Also state the typed API between modules (no `getattr` probing).
- **Why:** `plan.md` put the registry and ticker into the 858-line `background_tasks.py`. quality-1 and quality-2 then spent two fix rounds and two full validation reruns splitting it into `foreground_tasks.py` and `attached_process.py`.
- **Expected effect on next rep:** Code quality is likely clean in round 1, saving two fixer runs, two conductor validation reruns and two reviewer runs.

### 6. Verify skill: seeded panel state for volume-dependent UI
- **Target layer:** skill (`.agents/skills/verify/SKILL.md`)
- **Change:** Add a recipe that drives the scratch server with deterministic shell work and no model turns. It uses a one-off script that runs against the live session's manager through the existing tool path, or, if no such hook exists, a single model turn with a fixed prompt that starts, for example, 12 quick foreground commands and 2 concurrent background loops that print at different intervals. Record the exact prompt or script in the skill so it can be reused, and say which panel states it reaches: more than 10 finished rows, reordering, Stop on a running foreground row.
- **Why:** `verify.md` accepted AC5, AC6 and foreground Stop on unit tests only, because each needs many tasks or concurrent output.
- **Expected effect on next rep:** Live coverage of pagination, reordering and Stop, at a known and fixed token cost.

## Prompt / Skill / Command Mutations

`.agents/commands/review.md` (new checklist item):

```text
- Concurrency lifecycle: for every new thread, timer, executor, asyncio task or polling loop,
  confirm (a) the owner's close()/stop() signals it (threading.Event) and joins it with a timeout,
  (b) waits use Event.wait(interval), never time.sleep, (c) every test that starts it closes the
  owner (finally or fixture). A thread that only "exits on its next tick" is a finding. Tests in
  this repo patch "<module>.time.sleep" globally; a live thread on time.sleep breaks them by order.
```

`AGENTS.md`, Testing Conventions (new bullets):

```text
- Background threads must be stoppable: wait on a threading.Event, and have the owner's close()
  set it and join(timeout). Tests that create a manager or registry that can start threads must
  close it (fixture or finally).
- monkeypatch.setattr("<module>.time.sleep", ...) replaces time.sleep process-wide, including in
  other threads. For new retry or poll code, add a module seam (_sleep = time.sleep) and patch that.
```

`.agents/commands/factory.md`, Routing on failure (replace the CI bullet):

```text
- CI on master red after merge: rerun failed jobs once (gh run rerun <id> --failed); reproduce
  locally with the touched test files plus the failing file; record the classification
  (flaky-unrelated | order-dependent-from-diff | deterministic) in release.md; set blocked and name
  a fix-forward /factory task in the handoff and the blocked issue comment.
```

`.agents/commands/plan.md` (new requirement):

```text
- Size budget: for each file you add code to, give current lines and estimated growth. If it would
  cross 1000 lines, put the new component in a new module with a typed API.
```

## Next Rep
- Plan: put new stateful components (registry, ticker) in new modules from the start, with a `close()` that stops and joins threads, and a test fixture that closes managers.
- Build: the thread-leak guard (Change 3) catches leaks in build, while they are cheap to fix.
- Review: the lifecycle checklist runs in round 1, and code quality should pass in one round.
- Verify: use the seeded-work recipe to check pagination, reordering and foreground Stop live.
- Release: if `master` still goes red, classify the failure and open a fix-forward task immediately.
- Immediate follow-up for this task (fix forward, not part of learn): `ActivityTicker` should wait on a stop `Event` and be stopped and joined by `BackgroundTaskManager.close()`. Tests that start tickers should close their managers. Then rerun `tests/test_background_tasks.py tests/test_shell_tool.py tests/test_openai_provider.py` together and the full suite.

## Memory candidates
- [unverified 2026-12-01] `master` is red since `7882b0de` (PR #476). `test_openai_request_turn_does_not_retry_insufficient_quota` fails in CI run 46756943186. The suspected cause is a leaked `pbi-agent-bg-activity` `ActivityTicker` thread (`tools/foreground_tasks.py`) spinning on a globally patched `time.sleep`. Fix forward: Event-based wait, stop and join in `BackgroundTaskManager.close()`, close managers in tests.
- Trap: tests patch `"<module>.time.sleep"` as a string target (7 files), which replaces `time.sleep` process-wide, so any live background thread that calls `time.sleep` makes those tests fail depending on order.

## Verdict
learn: 6 proposals
