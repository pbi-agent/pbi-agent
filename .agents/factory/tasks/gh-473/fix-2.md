fix: done

# Fix 2: gh-473

## Findings fixed
- [major] Derive the hover gate and the state borders from one value (`webapp/src/components/session/Composer.tsx`).
  - I confirmed the finding. `showHoverBorder` repeated the four state conditions that were also applied separately as row classes.
  - I added a module-level `type ComposerInputStateBorder = "shell" | "interactive" | "processing" | "recording"` and an `INPUT_STATE_BORDER_CLASS` map from each state to its existing `*:data-[slot=input-group]:border-*` class.
  - The component now computes one `inputStateBorder` (a state or `null`). The row applies `INPUT_STATE_BORDER_CLASS[inputStateBorder]`, and `showHoverBorder = composerInputAvailable && inputStateBorder === null`.
  - The `data-shell`, `data-interactive`, `data-processing` and `data-recording` attributes and `animate-pulse` are unchanged.

## Findings not fixed
None.

## Files changed
- `webapp/src/components/session/Composer.tsx`: the refactor above.
- `webapp/src/components/session/Composer.test.tsx`: two new tests pin the combined-state behavior.
  - Shell plus interactive: the row has `border-primary`, does not have `border-chart-4`, and has no hover border.
  - Processing plus interactive: the row has `border-primary/70` and does not have `border-primary`.
- `src/pbi_agent/web/static/app/`: rebuilt with `bunx bun@1.4.4 run web:build`.
  - New JS chunk hashes: `index-BCYmIZfQ.js`, `SessionPage-Ds0spjHW.js`, `BoardPage-C5pPUupV.js`, `DashboardPage-CKB_oX87.js`, `RunDetailModal-Cw5YQxqr.js` and `SettingsPage-BY1mE9s9.js`.
  - `index.html` was updated to match.
  - The CSS file is unchanged (`index-AYvwIl-6.css`).

## Behavior equivalence
- Before the change, several state classes could sit on the row at the same time. All of them have equal specificity, so the rule that comes last in the generated CSS wins.
- I read the order of these rules in the built `index-AYvwIl-6.css`. Character offsets:
  - `border-chart-4` (shell): 106713
  - `border-destructive/50` (recording): 106819
  - `border-primary` (interactive): 107140
  - `border-primary/70` (processing): 107523
- The effective precedence is therefore processing > interactive > recording > shell. The new ternary picks the state in exactly that order, so the same border wins in every combination. Shell plus interactive still shows `border-primary`, and any combination that includes processing still shows `border-primary/70`.
- Hover was previously off when any of the four conditions was true. It is now off when `inputStateBorder !== null`, which is the same set of conditions.
- The rebuild produced a byte-identical CSS file (same content hash, `index-AYvwIl-6.css`), so no utility was added or removed. Only which classes appear in the className changed: superseded classes are no longer emitted.
- Existing tests pass unchanged, including the shell, interactive, recording, processing and ended-session hover tests.

## Validation
```text
bunx vitest run --config webapp/vitest.config.ts webapp/src/components/session/Composer.test.tsx -> 99 passed
bunx bun@1.4.4 run web:build -> built; index-AYvwIl-6.css hash unchanged
bun run test:web   -> Test Files 63 passed (63); Tests 945 passed (945); exit 0
bun run lint       -> eslint webapp/src webapp/vite.config.ts: exit 0
bun run typecheck  -> tsc -p webapp/tsconfig.json --noEmit: exit 0
```
