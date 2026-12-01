# Retrospective Report: gh-473 (chat input contrast)

Sources: the task folder (`task.md` gate and stage logs, `intake.md`, `plan.md`, `build.md`, `review-1/2.md`, `fix-1/2.md`, `quality-1/2.md`, `verify.md`, `release.md`), the conductor notes passed to this stage, `gh pr view 474`, `eslint.config.mjs`, `.agents/skills/verify/SKILL.md`, `.agents/commands/factory.md`, `.agents/factory/profiles.md`, `MEMORY.md`. The conductor ran in Claude Code, so I did not search the pbi-agent session DB for this run. It would have no trace.

## Outcome
Validated win. PR #474 merged (`4ef14250`), PR checks and merge-commit CI are green, and issue #473 is closed. AC1–5 are backed by contrast measurements taken three times (build, then a separate conductor script at verify, which matched to two decimals). AC6 was met after release: the conductor posted 9 screenshots as a PR comment.

## Evidence from Trace
- **Intake found the real root cause.** It was not the tokens. `has-disabled:opacity-50` on the shared `InputGroup` fired on the disabled mic button, so on a no-STT install the enabled composer was pixel-identical to the disabled one (`intake.md` Findings, measured tables). Plan and build relied on this directly.
- **The plan prescribed something lint rejects.** `plan.md` §2 put `border-foreground/50 bg-card shadow-sm …` on `<InputGroup className>`. `build.md` Validation: "first attempt with className overrides: 5 x shadcn/no-restyle errors -> moved to variant". The rule is `eslint.config.mjs:29` (`"shadcn/no-restyle": [level, { allow: ["layout"] }]`). Neither `AGENTS.md` nor the shadcn skill mentions it, and the planner did not know about it (conductor note).
- **A plan-prescribed duplication became a major quality finding.** `plan.md` §2 defined `showHoverBorder` by repeating the four state-border conditions. `quality-1.md` flagged it as major, and fix-2 replaced it with one `inputStateBorder`, which cost a bundle rebuild and a full live re-check at verify.
- **A test-assertion trap.** `review-1.md` P3: `.not.toHaveClass(a, b, c)` passes as soon as any one class is missing, so both negative guards in the new `input-group.test.tsx` were weak. Fix-1 split them.
- **Unreproduced web flakes.** `task.md` Stage log (build): `bun run test:web` failed 2 of 6 runs. In one the "unhandled error" was "not captured"; the other was a `SessionPage.test.tsx` linked-line test. Both were recorded as "not verified on base". Neither recurred in 3 later runs.
- **Measurement was improvised three times.** The intake (`measure.js`), the build (`measure2.js`) and the conductor's verify script each re-derived the same method: resolve colors through a canvas, composite alpha and group opacity, compute WCAG 2.x luminance, and disable transitions. The conductor also hit three gotchas the verify skill does not mention:
  - With the browser pane hidden at load, `innerWidth` was 0 and the textarea auto-sized to 200px.
  - The composer textarea autofocuses, so "idle" needs an explicit `blur()`.
  - The textarea's own `color` is transparent; the visible text is on the overlay sibling.
  `verify.md` left the sim-disabled ratios as "-" (opacity not composited), while `build.md` composited them. The two methods differ.
- **Getting the screenshots onto the PR was a gap in the process.** `plan.md` Risks flagged that `gh` cannot upload images. The release gate decided the conductor would attach them through Claude in Chrome. GitHub's comment box exposes no `input[type=file]`, so it worked only by staging the files in a temporary file input and dispatching a synthetic `paste` event on the comment textarea. `release.md` Notes record that the conductor would attach the images and that the PR body had a placeholder line. Nothing in `release.md` records that the upload happened. Only the `task.md` stage log does, and the operator could not know about it.
- **Gates.** intake, plan, build, review and verify were `auto_pass`; release was `approved_unchanged`. There were no human change requests and no stage reruns other than the two reviewer fix loops.
- **Pre-existing pytest failure.** `tests/cli/test_sessions.py::…::test_main_run_with_session_id_uses_saved_session_directory` fails because the temp path has `/T/` and the stored directory has lowercased `/t/`. No Python changed, and it was not rerun on a clean checkout (`verify.md`).

## Where the Workflow Broke Down
1. **Plan-to-lint mismatch.** The planner wrote exact `className` strings for a shadcn primitive without knowing a lint rule forbids them. The builder had to redesign the approach as a `cva` variant mid-build. It handled this well, but it was an unplanned design choice with no human or plan review before it was made.
2. **Avoidable review rounds.** Both review findings (a weak multi-class negative assertion, and duplicated gating conditions that came from the plan) are generic patterns. Preventing them would have saved fix-1, fix-2, a rebuild and a full verify live check instead of a smoke check.
3. **Measurement rework and drift.** Three scripts, three sets of environment gotchas, and two slightly different disabled-row methods.
4. **Flake triage without evidence.** An uncaptured unhandled error cannot be investigated later. The `MEMORY.md` entry is `[unverified]` with no stack trace.
5. **The image-attachment route was decided late.** It was settled only at the release gate, and the working procedure lives only in conductor notes and a daily-log line.

## Customization Diagnosis
- The `shadcn/no-restyle` constraint is a repo rule that every planner and builder needs before writing UI code, so it belongs in **`AGENTS.md`**, which every agent preloads. The planner command would be too narrow, because builders and fixers hit it too.
- The `toHaveClass` multi-argument trap is a repo testing convention, so it belongs in **`AGENTS.md`** Testing Conventions.
- The contrast and visual-state measurement method and the browser-pane gotchas are a reusable procedure, so they belong in the **skill** `.agents/skills/verify/SKILL.md`.
- Flaky web-test evidence capture is a repo testing convention that sits next to the existing known-flaky pytest rule, so it belongs in **`AGENTS.md`**.
- Who attaches PR images, and when, is stage framing, so it belongs in the **command** `.agents/commands/factory.md`.
- How to upload images to a GitHub PR through Claude in Chrome is a reusable procedure, so it should be a **skill**.

## Recommended Changes

### 1. Document `shadcn/no-restyle` in the frontend conventions
- **Target layer:** `AGENTS.md` (Frontend UI Conventions)
- **Change:** Add one bullet (draft below).
- **Why:** `plan.md` §2 prescribed `className` color, border and shadow utilities on `<InputGroup>`. `build.md`: "5 x shadcn/no-restyle errors -> moved to variant". The planner did not know the rule, which is configured at `eslint.config.mjs:29` with `allow: ["layout"]`.
- **Expected effect on next rep:** The planner designs the variant up front, so the builder no longer deviates mid-build and the plan matches the diff. This improves reliability and speed.

### 2. Warn about multi-argument `not.toHaveClass`
- **Target layer:** `AGENTS.md` (Testing Conventions, webapp bullets)
- **Change:** Add a bullet: "`expect(el).not.toHaveClass(a, b)` passes when *any* one class is missing; assert absent classes one at a time (`for (const c of [...]) expect(el).not.toHaveClass(c)`)."
- **Why:** `review-1.md` P3 found both negative guards in `input-group.test.tsx` were too weak to catch a regression, which required fix-1.
- **Expected effect on next rep:** Removes a reviewer round for a mechanical test bug.

### 3. Add a visual-state / contrast measurement recipe to the verify skill
- **Target layer:** skill (`.agents/skills/verify/SKILL.md`, new "Visual states and contrast" subsection under Scratch server, plus Gotchas bullets)
- **Change:** Add the recipe and gotchas below. Also commit the measuring function as `.agents/skills/verify/scripts/contrast.js`, a cleaned-up version of the build's `measure2.js` from the scratchpad, if it still exists. Stages would then paste it into `javascript_tool` instead of rewriting it.
- **Why:** The intake, build and conductor wrote three separate scripts for the same method. `verify.md` disabled rows differ in method from `build.md`, because group opacity was not composited. The conductor hit three gotchas: the hidden pane gave `innerWidth` 0 and a 200px textarea, autofocus spoiled the "idle" state, and the textarea color is transparent.
- **Expected effect on next rep:** One consistent method across intake, build and verify, and fewer bad first measurements. This improves speed and reliability.

### 4. Capture evidence for unrelated web-test failures
- **Target layer:** `AGENTS.md` (Testing Conventions, next to the known-flaky pytest bullet)
- **Change:** Add a bullet (draft below).
- **Why:** In the `task.md` Stage log (build), one failing run's "unhandled error" was "not captured", and neither failure was checked on base. The `MEMORY.md` entry is `[unverified]` with no test name for the unhandled error. A future flake cannot be matched against it.
- **Expected effect on next rep:** Turns vague flake notes into actionable follow-ups and lets a later task confirm or dismiss a known flake. This helps adaptability.

### 5. Decide the PR-image route at intake, not at the release gate
- **Target layer:** command (`.agents/commands/factory.md`, Intake and Release stage notes)
- **Change:** In the intake note: "If an acceptance criterion requires images on the PR, record the attachment route in `task.md` Environment notes: conductor via browser (default when Claude in Chrome is connected), or human at release." In the release note: "Pass that route to `operator`. The PR body links to a screenshots comment rather than a placeholder. After a conductor upload, record it in the Stage log and check the comment renders with `gh pr view <n> --json comments`."
- **Why:** `plan.md` Risks already flagged that `gh` cannot upload images. The choice was still made only at the release gate. `release.md` therefore describes the upload as a pending manual step, and the upload's success is recorded only in `task.md`.
- **Expected effect on next rep:** No open question at the release gate, and `release.md` matches what happened. This improves reliability.

### 6. Record the PR image-upload procedure as a skill
- **Target layer:** skill (new `.agents/skills/github-pr-images/SKILL.md`; the existing `browser-use` skill is for the CDP harness, not Claude in Chrome)
- **Change:** Write a short procedure (draft below).
- **Why:** `gh` cannot upload images, and GitHub's comment box has no `input[type=file]` in the DOM. The working method (stage the files in a temporary file input, dispatch a synthetic `paste` event on the comment textarea) exists only in conductor notes and a `MEMORY.md` daily-log line, which will be distilled away.
- **Expected effect on next rep:** The next UI task with a screenshot AC can attach images in minutes without rediscovering the method. This improves speed.

## Prompt / Skill / Command Mutations

**1. `AGENTS.md`, Frontend UI Conventions, new bullet:**
```text
- Lint rule `shadcn/no-restyle` (`eslint.config.mjs`, `allow: ["layout"]`) rejects color, border, background and shadow utilities passed through `className` to `webapp/src/components/ui/*` primitives. Only layout classes are allowed at the call site. For a visual variant, add an opt-in `cva` variant in the primitive (default variant unchanged) and pin it with a primitive test.
```

**3. `.agents/skills/verify/SKILL.md`, new subsection:**
```text
## Visual states and contrast
- Load the page with the browser pane visible. If the pane is hidden at load, innerWidth is 0 and auto-sizing elements (composer textarea) measure wrong; reload with the pane visible.
- Disable transitions before measuring: inject `*{transition:none!important;animation:none!important}`.
- Idle: call `document.activeElement.blur()` first; the composer textarea autofocuses.
- Hover with a real pointer hover, focus with a real click. Simulate disabled by setting `el.disabled = true` in the DOM and say so.
- Resolve computed colors through a 1x1 canvas; composite alpha over the nearest opaque ancestor background, then composite group `opacity` over the page; WCAG 2.x relative luminance. Use `scripts/contrast.js`.
- Composer text color: the textarea's `color` is transparent; read the overlay sibling (`text-foreground`).
- Record text and placeholder vs surface, and edge vs page and vs surface, per theme (light, dark, prism).
```

**4. `AGENTS.md`, Testing Conventions, new bullet:**
```text
- On a `bun run test:web` failure in files the diff does not touch: save the full output (`bun run test:web 2>&1 | tee <scratch>/test-web-<n>.log`), record the test name or the unhandled error's first stack frame, rerun that file alone (`bunx vitest run --config webapp/vitest.config.ts <file>`) and the full suite once, and record both results. Known: `SessionPage.test.tsx` "jumps to the linked line…" failed 1 of 6 runs during gh-473.
```

**6. `.agents/skills/github-pr-images/SKILL.md` outline:**
```text
- `gh` cannot upload images to PR bodies or comments. Use Claude in Chrome on the PR page (human's signed-in session).
- The comment box has no input[type=file]. In javascript_tool: create a temporary <input type=file>, set its files from a DataTransfer built from the image bytes (fetch them from a local scratch server or read them as base64), then dispatch a ClipboardEvent('paste', {clipboardData: dt}) on the comment textarea and wait for each upload to finish (the "Uploading…" text is replaced by a markdown image link).
- Check the markdown before submitting; submitting the comment is an irreversible action, so follow the session's confirmation rules.
- Afterwards verify with `gh pr view <n> --json comments` that the comment contains the image links.
```

## Next Rep
- **Intake:** settle the PR-image route if an AC needs screenshots (proposal 5). Measure baselines with the shared contrast script (proposal 3).
- **Plan:** for any styling of a `components/ui` primitive, plan a `cva` variant from the start (proposal 1). Derive new conditional classes from one state value instead of repeating conditions.
- **Build:** write negative class assertions one class at a time (proposal 2). On a web-test flake, capture the log and rerun the file in isolation (proposal 4).
- **Verify:** reuse the build's measuring script rather than writing a new one, so the numbers can be compared.
- **Release:** the operator links to a screenshots comment, and the conductor uploads with the skill procedure (proposal 6).

## Memory candidates
- `shadcn/no-restyle` (`eslint.config.mjs:29`) rejects color, border and shadow `className` overrides on shadcn primitives; add a `cva` variant instead. This is now in the 2026-12-01 daily log; promote it to the index unless proposal 1 lands in `AGENTS.md`. [verified 2026-12-01]
- Browser-pane measuring gotchas: the hidden pane gives `innerWidth` 0 at load, the composer textarea autofocuses (`blur()` before idle), and composer text color lives on the overlay, not the textarea. Only needed if proposal 3 is not applied. [verified 2026-12-01]
- Uploading PR images: `gh` cannot do it. Use Claude in Chrome with a temporary file input plus a synthetic `paste` on the comment textarea (9 images on PR #474). Keep this until proposal 6 exists. [verified 2026-12-01]
- The existing `[unverified]` pytest note (`/T/` vs `/t/` temp-path case) should be verified on clean `master` at the next Python task. If it reproduces, add it to `AGENTS.md` next to the known-flaky test. The dark shell-border follow-up is already in `MEMORY.md` line 25, so no new entry is needed.

## Verdict
learn: 6 proposals
