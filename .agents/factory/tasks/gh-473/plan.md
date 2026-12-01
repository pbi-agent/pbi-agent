# Plan: gh-473 — make the chat input read as active

plan: ready

## Summary
Two independent defects make the composer look disabled (intake): the shared `InputGroup` dims itself whenever *any* descendant is disabled (the mic button, on every install without speech-to-text), and the enabled composer has a 1.3–1.5:1 boundary, no surface separation and no hover state.

The fix has two parts:
1. **Shared primitive, one narrow change:** scope the disabled dimming of `InputGroup` to its control (`[data-slot=input-group-control]:disabled`) instead of any descendant.
2. **Composer only:** raised surface, a 3:1 idle border, a hover border and an accent focus border, all from existing semantic tokens. No new tokens, no change to `tokens.css`, no `dark:` classes.

One build group. About 4 source files and 40–70 changed lines, plus the rebuilt tracked bundle. Risk stays `normal`.

## Decisions
| Question | Decision | Reason |
| --- | --- | --- |
| Shared primitive or composer-only | Both, split by concern. The `has-disabled` scoping goes in `webapp/src/components/ui/input-group.tsx`; every visual change goes on the composer's `<InputGroup className>`. | The dimming defect lives in the primitive, and overriding it from the composer needs four counter-classes. The other two consumers (`SidebarSearchField.tsx`, `DashboardPage.tsx`) have no disabled descendants, so they render the same. Border, surface and hover changes in the primitive would restyle them, which is out of scope. |
| New tokens or existing ones | Existing only: `card`, `foreground`, `primary`, plus the stock `shadow-sm`. `tokens.css` and `index.css` are not touched. | One utility per state reaches 3:1 in all three themes (table below). Raising global `--input`/`--border` would restyle every input and card. |
| Surface | `bg-card shadow-sm`. In dark and prism the primitive's existing `dark:bg-input/30` still wins, so the surface there stays `#151516` / `#161d31`. No `dark:bg-card` is added. | Light gets a white surface on the `#f8fafc` page and lifts the placeholder from 4.55 to 4.76. Dark/prism already sit about 1.1:1 above the page; the border carries the boundary. Adding a `dark:` class would break AC5. |
| Idle border | `border-foreground/50` | 3.26 / 5.61 / 4.70 against the page (light / dark / prism). |
| Hover border | `hover:border-foreground/70`, applied only when the composer is enabled and no state border is active | The state borders and `hover:` have equal specificity (0,2,0), so an unconditional hover could override shell/processing/recording by stylesheet order. |
| Focus border | `has-[[data-slot=input-group-control]:focus-visible]:border-primary` (replaces the primitive's `border-ring` through tailwind-merge); the primitive's `ring-3 ring-ring/50` halo stays | In dark, `ring` (`#a1a1aa`) is too close to the new idle border (`#888888`); `primary` is `#fafafa`. In light and prism `primary` equals `ring`, so nothing changes there. |
| Processing border | `border-primary/40` → `border-primary/70` | In dark, `primary/40` (`#717171`) would be nearly the same as the new idle border (`#888888`). Shell (`border-chart-4`), interactive (`border-primary`) and recording (`border-destructive/50`) stay as they are. |
| Disabled look | Unchanged rule, now correctly scoped: 50% opacity and `bg-input/50` only when the textarea is disabled | Enabled is opacity 1 with a 3:1 border; disabled is opacity 0.5 with a border under 2.5:1. WCAG exempts disabled controls from contrast minimums. |
| Docs | No docs change | Visual only: no setting, command, shortcut or behavior changes, and `docs/` has no composer screenshot. `build.md` records this reason. `bun run docs:build` is not needed. |

Expected contrast, computed from tokens (the build must replace these with measured values):

```text
state / pair                      light   dark    prism   required
text : surface                    17.85   17.48   12.98   4.5
placeholder : surface              4.76    7.12    9.84   4.5
idle border : page                 3.26    5.61    4.70   3
idle border : surface              3.41    5.15    4.25   3
hover border : page                6.31    9.71    7.72   3
focus border : page                4.94   19.06   10.83   3
shell border : page (unchanged)    2.68    2.57    5.84   not in AC
processing p/70 : page             2.89    9.71    6.04   not in AC
recording d/50 : page (unchanged)  2.19    2.75    3.77   not in AC
surface: light #ffffff, dark #151516, prism #161d31; page: #f8fafc, #09090b, #0b1326
```

## Changes

### 1. `webapp/src/components/ui/input-group.tsx` (root class string only)
Replace three classes, nothing else:
- `has-disabled:bg-input/50` → `has-[[data-slot=input-group-control]:disabled]:bg-input/50`
- `has-disabled:opacity-50` → `has-[[data-slot=input-group-control]:disabled]:opacity-50`
- `dark:has-disabled:bg-input/80` → `dark:has-[[data-slot=input-group-control]:disabled]:bg-input/80`

The last one rewrites an existing `dark:` rule; it does not add one.

### 2. `webapp/src/components/session/Composer.tsx` (input row, about line 1504–1521)
- Add near `showProcessingAnimation`:
  `const showHoverBorder = composerInputAvailable && !isShellMode && !interactiveMode && !showProcessingAnimation && dictationState !== "recording";`
- Row: change `border-primary/40` to `border-primary/70` in the processing class.
- `<InputGroup className={cn("h-auto min-h-12 border-foreground/50 bg-card shadow-sm has-[[data-slot=input-group-control]:focus-visible]:border-primary", showHoverBorder && "hover:border-foreground/70")}>`
- No layout, markup or behavior change. Leave the second textarea (about line 1957) and the queued-follow-up and image cards alone.

### 3. Tests
- New `webapp/src/components/ui/input-group.test.tsx`:
  - the root has no class starting with `has-disabled:` or `dark:has-disabled:`;
  - the root has `has-[[data-slot=input-group-control]:disabled]:opacity-50`;
  - a `className` prop is merged (a passed `border-foreground/50` replaces `border-input`).
- `webapp/src/components/session/Composer.test.tsx`, new cases:
  - dictation unavailable, input available: the textbox is enabled, the "Start dictation" button is disabled, and the `[data-slot=input-group]` has `border-foreground/50`, `bg-card` and `hover:border-foreground/70`;
  - shell mode (`!ls`): the group has no `hover:border-foreground/70`; same for recording and processing;
  - input unavailable (ended session): the textbox is disabled and the group has no hover class;
  - processing: the row has `*:data-[slot=input-group]:border-primary/70`.
- jsdom does not evaluate `:has()` styles, so the class tests only guard the wiring. The rendered proof is the live verification below.

### 4. Tracked bundle
Rebuild `src/pbi_agent/web/static/app` with the CI-pinned Bun. Local Bun is 1.4.5, so run `bunx bun@1.4.4 run web:build` (as in gh-466), not plain `bun run web:build`.

## Acceptance criteria → proof
| AC | Proof (recorded in `build.md`) |
| --- | --- |
| 1 Distinct from page and cards | Live measurement in light, dark and prism: surface, border and shadow of the composer against the page (`bg-background`) and against a `bg-card` neighbour (paste a long text to get a snippet card above the input). After screenshots. Composer test for the surface and border classes. |
| 2 WCAG AA, ratios recorded | Measured table for all three themes: text, placeholder (≥ 4.5) and idle border against page and surface (≥ 3), with the mic disabled (no STT, as shipped). Same method as intake: computed styles, alpha and group opacity composited, WCAG 2.x luminance. Group opacity must read 1. |
| 3 Hover and focus | Measured hover border (real pointer hover) and focus border, each ≥ 3 against page and surface, in three themes, plus hover and focus screenshots. Composer test for the hover condition. |
| 4 Enabled vs disabled | Measured rows for enabled idle and for textarea disabled (set in the DOM, as intake did): opacity 1 vs 0.5 and different border ratios. `input-group.test.tsx` guards the scoping; the composer test covers enabled textbox with disabled mic. Screenshot pair. |
| 5 Semantic tokens only | Diff review: only `foreground`, `card`, `primary` utilities and `shadow-sm`; no raw colors, no new `dark:` class. `bun run lint` (includes `@shadcn/lint`) passes. |
| 6 Before/after screenshots | Before: `baseline/` (exists). After: `after/` in the task folder with the same names for light, dark and prism: `-idle-empty.png`, `-hover-empty.png`, `-focus-empty.png`, `-disabled-sim.png`, plus one full-viewport shot per theme. Attaching to the PR is a release step (see Risks). |

State borders: record the computed border color in each theme for shell (type `!ls`, live). Processing and recording need a running turn and an STT provider, so record them from the token table above and rely on the existing `data-processing` / `data-recording` tests. Check that no two of idle, shell, processing and recording share a color within one theme.

Live verification follows `.agents/skills/verify/SKILL.md`: scratch session DB and config (no STT provider), the rebuilt bundle, route `/sessions`, themes switched through the theme setting. Stop the server afterwards.

## Validation commands
```text
bun run test:web
bun run lint
bun run typecheck
bunx bun@1.4.4 run web:build
git status --short src/pbi_agent/web/static/app   # bundle changed and included
```
No Python or docs surface is touched, so no pytest, ruff, basedpyright or docs build.

## Assumptions
- 3:1 for the boundary is measured against both the page and the composer surface.
- The disabled state is exempt from the 4.5:1 and 3:1 minimums (WCAG); it only has to look different from enabled.
- While the textarea has focus, the focus border overrides the shell/interactive border. That is today's behavior (specificity 0,3,0 vs 0,2,0) and is left as is.
- The sidebar search and dashboard filters keep their current look; a spot check of both in one theme goes in `build.md`.

## Risks and flags
- Risk triggers: none. No API contract, provider, DB, CI, dependency or `.agents/**` design change; the source diff is about 4 files.
- The primitive now differs from upstream shadcn in three classes. A later `shadcn add input-group --overwrite` would bring the bug back; `input-group.test.tsx` catches that.
- AC6: task folders track only `.md` files today, and `gh` cannot upload images to a PR body. The release stage must either commit the six idle crops (`baseline/` and `after/` `{light,dark,prism}-idle-empty.png`) and link them by commit SHA, or the human attaches them at the release approval. This is a release-stage choice and does not block the build.
- If a measured ratio comes out under its minimum, raise only that utility's opacity one step (`/50` → `/60`, `/70` → `/80`) and re-measure. Do not add tokens.
