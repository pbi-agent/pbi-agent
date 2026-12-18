# Retrospective Report

## Outcome
validated win — PR #489 shipped the fresh-browser default while preserving saved choices and API/CLI defaults; post-merge tests and docs deployment passed, and #488 closed.

## Evidence from Trace
- `intake.md` reproduced fresh off on master. `build.md` and `verify.md` showed fresh on, both saved states surviving reload, and matching first-message flags. Empty creation still omitted the flag. Browser interception stopped before provider execution; runtime inspection established tool availability, not actual model use.
- `build.md` recorded 971 passing web tests under Bun 1.4.4, clean lint and typecheck, and successful web and docs builds. After accounting for chunk references, only the expected initializer changed in the bundle.
- `review-1.md` and `quality-1.md` found no issues. The stage log shows one round throughout. The only human gate was release, `approved_unchanged`. `release.md` confirms merge at `9c35b3d5` and green PR and master workflows.

## Where the Workflow Broke Down
- Intake estimated 6–10 paths. Build counted 16 raw product paths but called risk normal using ten logical files. The conductor correctly recorded high risk before release. The conflicting handoff did not bypass approval.
- Verification incurred an isolated retry and a sequential full pytest rerun after a TTY timeout during parallel checks (2612 passed, 11 skipped). The trace does not establish causation or exact time lost. One recovered timeout does not justify a blanket serialization rule or flaky-test exemption.

## Customization Diagnosis
The factory profile defines the size trigger but leaves the counting unit ambiguous for hashed replacements. This affected gate selection, not implementation quality or review coverage.

## Recommended Changes
1. **Target layer:** factory profile — `.agents/factory/profiles.md`, Risk.
   - **Change:** Define the file-count trigger using distinct changed paths, with logical bundle counts reported separately for review.
   - **Why:** Six replaced chunks contributed twelve paths. Adding the index and three handwritten files yielded 16, not ten.
   - **Expected effect on next rep:** Builder and conductor would agree on high risk at handoff without changing thresholds or weakening release approval.

## Prompt / Skill / Command Mutations
> For the size trigger, count distinct task-related paths against the base before rename detection. Include new files intended for release even before staging. Count each deleted and added hashed asset separately. Report logical replacements only as review context. Record the raw count and any independent triggers when reassessing risk.

## Next Rep
Estimate both sides of hashed replacements during planning. After the pinned build, count actual paths before reporting risk and compare generated content with chunk references normalized. Reuse the clean-browser and saved-off checks at verification, distinguishing empty creation from the first tool-bearing message.

## Memory candidates
- The old web UI wrote `pbi-agent.interactive-mode` on mount. A stored `false` cannot distinguish a prior visit from an explicit opt-out, so #488 preserved both. Use an absent key to test the fresh default. [verified 2026-12-18]

## Verdict
learn: 1 proposals
