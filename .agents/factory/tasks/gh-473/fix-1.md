fix: done

# Fix 1: gh-473

## Findings fixed
- [P3] Split multi-class negative assertions so each class is checked (`webapp/src/components/ui/input-group.test.tsx`).
  - I confirmed the finding against the code. jest-dom's `.not.toHaveClass(a, b, c)` passes when any one of the classes is missing, so both guards were weak.
  - The default-variant test now loops over `["bg-card", "shadow-sm", "hover:border-foreground/70"]` and asserts `.not.toHaveClass(name)` for each class.
  - The raised-variant test now loops over `["border-input", "has-[[data-slot=input-group-control]:focus-visible]:border-ring"]` the same way.
  - I grepped for the same pattern elsewhere. Every other `.not.toHaveClass(` in `webapp/src/components/session/Composer.test.tsx` (lines 606, 612, 627, 639, 640, 648) passes a single class, so nothing else needed changing.

## Findings not fixed
None.

## Files changed
- `webapp/src/components/ui/input-group.test.tsx` (test only). No non-test file under `webapp/src` changed, so no bundle rebuild was needed.

## Validation
```text
bun run test:web   -> Test Files 63 passed (63); Tests 943 passed (943)
bun run lint       -> eslint webapp/src webapp/vite.config.ts: no errors
bun run typecheck  -> tsc -p webapp/tsconfig.json --noEmit: no errors
```
