findings: 1

### Findings

#### [P3] Split multi-class negative assertions so each class is checked

- title: Assert each absent class separately in input-group tests
- priority: 3
- confidence_score: 0.8
- absolute_file_path: /Users/drod/workspace/pbi-agent/webapp/src/components/ui/input-group.test.tsx
- line_range: 36-51
- jest-dom's `toHaveClass(a, b, c)` passes only when all classes are present, so `.not.toHaveClass(a, b, c)` passes as soon as any one of them is missing. At line 36 the default-variant guard would still pass if a regression added `bg-card` and `shadow-sm` to the default `InputGroup` (restyling `SidebarSearchField` and the `DashboardPage` filters) as long as `hover:border-foreground/70` stayed absent; at line 51 it would pass if tailwind-merge dropped `border-input` but kept the `focus-visible:border-ring` class (raised focus edge silently falling back to `ring`, which build.md notes is too close to the idle border in dark). build.md presents these tests as the guard for "default variant unchanged" and "raised replaces border and focus edge", so the assertions should check each class on its own, e.g. `for (const c of ["bg-card", "shadow-sm", "hover:border-foreground/70"]) expect(group).not.toHaveClass(c);` and the same for the two classes on line 51.

### Overall Correctness

- overall_correctness: patch is correct
- overall_explanation: The disabled dimming is correctly scoped to `[data-slot=input-group-control]` (which also fixes dimming from the disabled send/mic/enhance buttons in `ComposerActions.tsx`), the opt-in `raised` variant leaves the other `InputGroup` consumers unchanged, and the built CSS ordering holds: the state borders (0,2,0) beat the raised idle border (0,1,0), the gated `hover:` (0,2,0) never meets them, and the `:has(... :focus-visible)` focus edge (0,3,0) beats hover. The only finding is a test-strength issue, not a behavior bug.
- overall_confidence_score: 0.85
