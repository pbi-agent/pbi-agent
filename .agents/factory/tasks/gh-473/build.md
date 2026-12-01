build: checks-pass

# Build: gh-473, make the chat input read as active

## Summary
I implemented plan.md as a single group, with one forced deviation. The repo's lint rule `shadcn/no-restyle` (part of `bun run lint`) rejects color, border and shadow utilities passed through `className` to `<InputGroup>`. It says "Add a variant in webapp/src/components/ui/input-group.tsx". So I moved the composer treatment into an opt-in `InputGroup` variant (`variant="raised"` plus a `hoverBorder` boolean) instead of putting composer-side classes on the component. The utilities, tokens and conditions are exactly the ones in the plan, and the default variant renders as before. All web checks pass. Live measurement in light, dark and prism meets every AC threshold.

## Changed files
| File | Change |
| --- | --- |
| `webapp/src/components/ui/input-group.tsx` | (1) Disabled dimming is now scoped to the control. `has-disabled:bg-input/50`, `has-disabled:opacity-50` and `dark:has-disabled:bg-input/80` became `has-[[data-slot=input-group-control]:disabled]:…`. (2) The root classes moved into `cva` with variants `variant: default \| raised` and `hoverBorder: boolean` (both default to off). `raised` = `border-foreground/50 bg-card shadow-sm has-[[data-slot=input-group-control]:focus-visible]:border-primary`; `hoverBorder` = `hover:border-foreground/70`. (3) The root now has `data-variant`. The base class string is unchanged apart from (1). |
| `webapp/src/components/session/Composer.tsx` | Adds `showHoverBorder = composerInputAvailable && !isShellMode && !interactiveMode && !showProcessingAnimation && dictationState !== "recording"`. The input row's processing border goes from `border-primary/40` to `border-primary/70`. The input uses `<InputGroup variant="raised" hoverBorder={showHoverBorder} className="h-auto min-h-12">`. No layout, markup or behavior change. |
| `webapp/src/components/ui/input-group.test.tsx` (new) | Three tests. (a) A disabled descendant button leaves no `has-disabled:` / `dark:has-disabled:` class, and the control-scoped classes are present. (b) The default variant keeps `border-input`, the `border-ring` focus edge, and has no `bg-card`, shadow or hover class. (c) `raised` + `hoverBorder` replace the border and focus edge through tailwind-merge. |
| `webapp/src/components/session/Composer.test.tsx` | New `describe("input surface states")` with six cases. (1) Dictation unavailable: the textbox is enabled, the mic is disabled, and the group has the raised and hover classes plus the scoped disabled rule, with no `has-disabled:`. (2) Shell `!ls`: no hover class. (3) Interactive mode: no hover class. (4) Recording: no hover class. (5) Processing: the row has `border-primary/70` and not `/40`, and there is no hover class. (6) Ended session: the textbox is disabled and there is no hover class. |
| `src/pbi_agent/web/static/app/**` | The tracked bundle, rebuilt with `bunx bun@1.4.4 run web:build`. 7 old assets were removed, 7 new ones added, and `index.html` was updated. A second build produced an identical `git status` (md5 of the status list was the same before and after). |
| `.agents/factory/tasks/gh-473/after/*` (new) | After screenshots, listed below. |

There is no change to `tokens.css`, `index.css`, `docs/`, Python or the API. No raw colors were added and no new `dark:` class was added. The only `dark:` edit rewrites the existing disabled rule's selector.

## Validation
```text
bun run test:web                         -> Test Files 63 passed (63); Tests 943 passed (943)
bun run lint                             -> clean (eslint webapp/src webapp/vite.config.ts, exit 0)
                                            [first attempt with className overrides: 5 x shadcn/no-restyle errors -> moved to variant]
bun run typecheck                        -> clean (tsc -p webapp/tsconfig.json --noEmit)
bunx bun@1.4.4 run web:build             -> built; bundle diff present; rebuild reproducible
```
Red/green check: I put back `HEAD` versions of `Composer.tsx` and `input-group.tsx` while keeping the new tests. Three new tests failed: the input-group scoping test, the composer "mic disabled but enabled" test, and the processing `/70` test. The `-x` flag stops each file at its first failure. After I restored my versions, all 99 tests in those two files passed.

`bun install --frozen-lockfile` was needed first because `node_modules` was absent. The lockfile is unchanged.

## Live verification (verify skill, scratch server)
- I used the scratch dir from intake: `/private/tmp/claude-501/-Users-drod--claude-spares-spare-O0jsS3/7df4170f-86b4-4a94-9566-81db7e7a17e8/scratchpad/gh473/`. It holds the scratch `sessions.db` and a `config.json` passed through `PBI_AGENT_INTERNAL_CONFIG_PATH`, with a dummy generic provider and **no STT provider**, so the mic is disabled as on a fresh install. The workspace was `ws/`. Port 7473, route `/sessions`, browser pane viewport 800×600. No turns were sent and no tokens were spent.
- The server served the rebuilt bundle (`index-KPIO1-vX.js` / `index-AYvwIl-6.css`, checked with curl). I switched themes with `localStorage pbi-agent-theme` and a reload, and disabled transitions while measuring.
- The measuring script is `scratchpad/gh473/measure2.js`. It uses the intake method: computed colors are resolved through canvas, alpha is composited over the ancestor background, group opacity is composited over the page, and luminance follows WCAG 2.x. On top of that, the border is composited separately over the page and over the composer surface, and the focus ring is the box-shadow layer with a positive spread. Hover used a real pointer hover and focus used a real click. "sim-disabled" sets `textarea.disabled` in the DOM, as intake did.
- Stop: I ran `kill $(cat web.pid)`. Then `lsof -i :7473` showed the port free, and `pgrep -af '[p]bi-agent web --port 7473'` printed nothing. I reset the theme to `system`, reset the viewport, and closed the tab.

### Measured contrast (after)
```text
state                    theme  opacity surface  border   text:surf  ph:surf  border:page  border:surf  surf:page  ring:page
idle empty (mic disabled) light 1       #ffffff  #848993  17.85      4.76     3.38         3.41         1.05       -
hover empty              light  1       #ffffff  #555b68  17.85      4.76     6.53         6.67         1.05       -
focus empty              light  1       #ffffff  #2563eb  17.85      4.76     4.94         5.17         1.05       2.10
sim-disabled (textarea)  light  0.5     #f0f3f7  #bec1c7  3.17       1.82     1.72         1.68         1.07       -
idle empty (mic disabled) dark  1       #151516  #818182  17.54      7.14     5.14         5.12         1.09       -
hover empty              dark   1       #151516  #b1b1b2  17.54      7.14     9.33         8.92         1.09       -
focus empty              dark   1       #151516  #fafafa  17.54      7.14     19.06        17.54        1.09       2.70
sim-disabled (textarea)  dark   0.5     #19191b  #454547  4.55       2.37     2.09         2.09         1.13       -
idle empty (mic disabled) prism 1       #161d31  #727a92  12.97      9.83     4.35         4.23         1.11       -
hover empty              prism  1       #161d31  #9ca5be  12.97      9.83     7.52         7.06         1.11       -
focus empty              prism  1       #161d31  #adc6ff  12.97      9.83     10.83        9.80         1.11       3.56
sim-disabled (textarea)  prism  0.5     #192034  #3f475c  3.81       3.11     1.99         1.93         1.14       -
page (bg-background): light #f8fafc, dark #09090b, prism #0b1326
shadow-sm present on the composer in every theme: rgba(0,0,0,.1) 0 1px 3px, rgba(0,0,0,.1) 0 1px 2px -1px
```
Neighbouring `bg-card` (a paste-snippet card above the composer, created by a synthetic paste of 301 chars):
```text
theme  card     surface:card  composer border:card  (card's own border-border vs page, light: rgb(215,222,232) ~1.29)
light  #ffffff  1.00          3.41
dark   #18181b  1.03          5.07
prism  #171f33  1.02          4.19
```
State borders measured live (shell `!ls`), idle composer:
```text
theme  idle      shell (chart-4, unchanged)
light  #848993   #f97316 (2.68 vs page)
dark   #818182   #52525b (2.57 vs page)
prism  #727a92   #4d8eff (5.84 vs page)
```
I did not render processing and recording live, because they need a running turn and an STT provider. The plan's token table gives processing `primary/70` vs page as 2.89 / 9.71 / 6.04 and recording as unchanged. They are covered by the composer tests (classes, and no hover class). In each theme, idle, shell, processing and recording all have different colors.

## Acceptance criteria → evidence
| AC | Evidence | Result |
| --- | --- | --- |
| 1 Distinct from page and cards | Light: a white `bg-card` surface on the `#f8fafc` page, `shadow-sm`, and a border of 3.38 against the page. Dark and prism: the surface sits about 1.1:1 above the page with `shadow-sm`, and the border is 5.14 / 4.35 against the page. Against a `bg-card` neighbour the surfaces are nearly equal (1.00–1.03), so the composer border sets it apart: 3.41 / 5.07 / 4.19 against the card, while the card's own `border-border` is about 1.29 in light. Screenshots: `after/*-full-*.jpg`, `after/light-full-with-snippet-card.jpg`. Test: composer case (1). | pass |
| 2 WCAG AA, measured | Text 17.85 / 17.54 / 12.97 and placeholder 4.76 / 7.14 / 9.83 are each ≥ 4.5. The boundary against the page is 3.38 / 5.14 / 4.35 and against the surface 3.41 / 5.12 / 4.23, each ≥ 3. Measured with the mic disabled (shipped no-STT state), and group opacity read 1 in every theme. | pass |
| 3 Hover and focus | Hover border against the page is 6.53 / 9.33 / 7.52 and against the surface 6.67 / 8.92 / 7.06. Focus border against the page is 4.94 / 19.06 / 10.83 and against the surface 5.17 / 17.54 / 9.80. The ring halo alone is 2.10 / 2.70 / 3.56, but the focus edge is the border, which is ≥ 3 everywhere. Before this change there was no hover state (intake). Screenshots: `after/*-hover-empty.png`, `after/*-focus-empty.png`. Tests: composer cases 2–6 (hover only on the plain enabled composer). | pass |
| 4 Enabled vs disabled | Enabled has opacity 1 and a border of 3.38 / 5.14 / 4.35. The DOM-simulated disabled textarea has opacity 0.5, a border of 1.72 / 2.09 / 1.99, and dimmed text and placeholder, the same look as before. Previously idle-enabled looked the same as disabled (intake). Screenshots: `after/*-idle-empty.png` vs `after/*-disabled-sim.png`. Tests: `input-group.test.tsx` (a) and composer case (1). | pass |
| 5 Semantic tokens only | The diff uses only `foreground`, `card`, `primary` and `shadow-sm`. No raw colors, no new `dark:` class, no token changes. `bun run lint` (including shadcn rules) is clean. | pass |
| 6 Before/after screenshots | Before: `baseline/`. After: `after/` with the same names. Attaching them to the PR is a release-stage step (see below). | ready for release |

## After screenshots (`.agents/factory/tasks/gh-473/after/`)
- Composer crops, 760×70 PNG, region x 40–800, y 530–600 of an 800×600 viewport: `{light,dark,prism}-idle-empty.png`, `-hover-empty.png`, `-focus-empty.png`, `-disabled-sim.png`
- Full viewport, 800×600 JPG: `light-full-focus.jpg`, `light-full-with-snippet-card.jpg`, `dark-full-idle.jpg`, `prism-full-idle.jpg`
- The framing differs a little from `baseline/`: intake cropped at a different viewport width, so the composer sits at a different x offset. The state names match. There is no `*-idle-empty-sim-stt-enabled.png` after shot, because the idle-empty shot now *is* the enabled look; no simulation is needed.

## Shared-primitive spot check (prism)
- Sidebar search (`Search sessions`) and the two dashboard filters render with `data-variant="default"`, opacity 1, border `rgb(45,52,73)` (= prism `--input`, as before) and no shadow. None of them has a disabled descendant, so the change of disabled selector has no visible effect on them.

## Docs
No docs change is needed. This is a visual change to the composer only. No setting, command, shortcut or behavior changes, and `docs/` has no composer screenshot or description of its styling. `bun run docs:build` was not run.

## Assumptions (provisional)
- **Variant instead of composer className (design/implementation).** `bun run lint` would fail on the plan's literal approach, so I followed the rule's instruction and added an opt-in variant. The default variant does not change, so the other consumers keep their look. The cost is three more local differences from upstream shadcn `input-group`. `input-group.test.tsx` would catch a regression after a `shadcn add --overwrite`.
- **`hoverBorder` is a separate boolean, not part of `raised`.** State borders and `hover:` have equal specificity, so hover has to be switched off at the call site whenever a state border shows. The plan's gating logic is kept as it was.
- **Hover on a DOM-simulated disabled textarea.** In `sim-disabled` the hover class is still present, because the simulation only flips the DOM attribute and not React state. In a real disabled composer (`composerInputAvailable` false) the class is absent, which composer test (6) covers.

## Out-of-scope notes / follow-ups
- In dark, the shell border (`chart-4`, `#52525b`, 2.57) is now *less* prominent than the idle border (`#818182`). It is still a different color and the Shell badge shows the mode, but a reviewer may want shell to use a stronger token later. It is not in the ACs and is unchanged here.
- AC6: task folders track only `.md` files. The release stage has to commit the `baseline/` and `after/` idle crops and link them, or a human attaches them.
- Candidate memory note: "`shadcn/no-restyle` lint blocks color/border/shadow utilities in className on shadcn primitives; add a cva variant in the primitive instead [verified 2026-12-01]".

## Workspace state
- Unrelated dirty items left as found: `TODO.md` (conductor) and the task folder `.agents/factory/tasks/gh-473/`.
- Python, ruff, basedpyright and pytest were not run, because no Python surface was touched.
