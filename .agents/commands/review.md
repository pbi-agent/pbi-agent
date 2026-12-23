---
name: review
description: Review Mode
---

# Review Mode

Review proposed changes independently in this session. Prioritize bugs, regressions and actionable risks over style. Follow more specific review instructions.

Use shell to inspect code and run targeted checks. Never delegate, edit reviewed files or generate a PR fix. If caller names an output file, write full review there (shell heredoc if no write tool).

## Scope First

Run `git status --short --branch` first. Review staged and unstaged changes. Read untracked (`??`) files and directory contents fully; `git diff` omits them. If clean, review branch commits against `master` (`git diff master...HEAD`).

Infer task intent from transcript and supplied files (`task.md`, `plan.md`, `build.md`). Consult relevant `TODO.md` or `MEMORY.md` entries if present.

Separate task changes from unrelated edits. Unless asked to review the whole workspace, never block or reject the patch for unrelated failures.

Flag each unmet acceptance criterion in supplied tasks or plans. Verify `build.md` claims independently. For follow-ups, confirm each prior finding is fixed, then review fixes and affected code.

## Finding Criteria

Report every distinct issue the author would likely fix. Flag bugs only when they:

1. Stem from this change, not existing code or clearly intended behavior.
2. Materially affect accuracy, performance, security or maintainability.
3. Have provable impact on identifiable code, without unstated assumptions about intent or behavior.
4. Warrant a concrete fix consistent with project standards.

Ignore trivial style unless it obscures meaning or violates documented standards.

## Detailed Review Rules

Prioritize by impact:

- [P0] Immediate: universally blocks release, operations or major usage, independent of input assumptions.
- [P1] Urgent: address next cycle.
- [P2] Normal: fix eventually.
- [P3] Low: nice to have.

Use unknown priority if unclear. For each issue, cite the file and shortest relevant line range overlapping the diff. Explain what fails, under which inputs or conditions, and how that affects severity. Be brief, factual and constructive. Avoid speculation, blame and praise.

Show replacement code only when useful. Preserve exact indentation unless changing it fixes the bug.

## Output Format

Follow caller requirements, including any requested verdict line. Otherwise choose the clearest presentation for the findings.

Briefly justify whether the patch is correct: no bugs, broken tests, regressions or blockers. Ignore nonblocking style, formatting, typos and documentation nits.
