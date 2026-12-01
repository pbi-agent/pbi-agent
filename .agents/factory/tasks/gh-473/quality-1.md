findings: 1

### Code Quality Findings

- title: Derive hover gate and state borders from one value
- severity: major
- file:line: webapp/src/components/session/Composer.tsx:793
- issue: `showHoverBorder` re-lists the four state-border conditions applied separately at lines 1523-1527; adding a state border later needs both edited, or `hover:` silently overrides it.
- fix: Compute one `inputStateBorder` (`"shell" | "interactive" | "processing" | "recording" | null`) mapped to the row border class, and set `hoverBorder={composerInputAvailable && !inputStateBorder}`.

### Overall Assessment

Maintainable enough to land; the variant API fits shadcn conventions, but the duplicated state-border gate should collapse into one source.

findings: 1
