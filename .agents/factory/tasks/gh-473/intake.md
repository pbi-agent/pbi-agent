# Intake: gh-473 — chat input looks disabled

## Summary
Reproduced on `master` (v0.69.0 tracked bundle) in all three resolved themes (light, dark, prism). The main cause is not only weak tokens. The composer's `InputGroup` uses shadcn's `has-disabled:opacity-50 has-disabled:bg-input/50`, which fires when *any* descendant is disabled. With an empty input and no speech-to-text provider configured, the mic button is disabled, so the whole enabled composer renders at 50% opacity. It is pixel-identical to the real disabled state. Even without that, the enabled composer's boundary is about 1.3–1.5:1 against the page in every theme, and there is no hover state. Type `build` still fits; risk stays `normal`.

## Findings
- `webapp/src/components/ui/input-group.tsx:17` — `InputGroup` root classes: `border border-input`, no background in light, `dark:bg-input/30` (the `dark` variant is `.dark *`, `webapp/src/styles/index.css:9`, and `ThemeProvider.tsx:52` sets `.dark` for both `dark` and `prism`), `has-disabled:bg-input/50 has-disabled:opacity-50 dark:has-disabled:bg-input/80`. Focus is `has-[[data-slot=input-group-control]:focus-visible]:border-ring ring-3 ring-ring/50`. There is **no `hover:` style at all**.
- **Root cause of "looks disabled" (confirmed live).** `has-disabled` matches any `:disabled` descendant, not just the textarea. `ComposerActions.tsx:268-270,312`: with an empty input, the mic button shows (`showDictationAction`, `ComposerActions.tsx:114-115`) and is `disabled` when `canStartDictation` is false. That happens when no STT provider is configured (`SessionPage.tsx:894-909`, which is also the state while config loads). Live DOM: `disabledInside: ["Start dictation"]`, textarea `disabled: false`, group `opacity: 0.5`. The measured contrast numbers for "idle empty" and "textarea truly disabled" are identical in every theme (tables below). Other transient triggers of the same dimming (inferred from code): stop button disabled while interrupting (`ComposerActions.tsx:282`), mic disabled while transcribing, enhance/send disabled while an enhancement is pending (`:344,:372`), and the Actions `+` button in shell mode (`Composer.tsx:1536`).
- `webapp/src/components/ui/textarea.tsx:10` — `placeholder:text-muted-foreground`; `InputGroupTextarea` (`input-group.tsx:141`) forces `bg-transparent`, `focus-visible:ring-0`. Typed text is drawn by the highlight overlay (`Composer.tsx:1577-1580`, `text-foreground`; the textarea text is transparent).
- `webapp/src/components/session/Composer.tsx:1504-1519` — the composer row adds state borders through `*:data-[slot=input-group]:border-*`: shell `border-chart-4`, interactive `border-primary`, processing `border-primary/40`, recording `border-destructive/50`, follow-up-ready `animate-pulse`. A fix must keep these distinguishable.
- `webapp/src/styles/tokens.css:3-143` (prism `:root` default), `:145-208` (`[data-theme='light']`), `:210-264` (`[data-theme='dark']`). Relevant tokens: light `--background #f8fafc`, `--card #fff`, `--input`=`--border #d7dee8`, `--muted-foreground #64748b`, `--ring #2563eb`. Dark: `--background #09090b`, `--card #18181b`, `--border` white 12%, `--input` white 16%, `--ring #a1a1aa`. Prism: `--background #0b1326`, `--card #171f33`, `--border #424754`, `--input #2d3449`, `--ring #adc6ff`.
- Composer surround is `bg-background` (ancestors `SessionPage` `flex ... bg-background`). Neighbouring cards (timeline, queued follow-ups `Composer.tsx:1806`, image chips `:1931`) use `bg-card`. Token contrast, computed from the tokens rather than rendered (no timeline cards were on screen): card vs background is 1.05 (light), 1.12 (dark), 1.13 (prism). Enabled composer bg vs card is 1.05 / 1.03 / 1.02, so the composer and the cards share essentially the same surface level.
- `InputGroup` is shared with `SidebarSearchField.tsx:34` and `DashboardPage.tsx:67,79`. Changing the primitive's `has-disabled` rule or its border/hover changes those too. A composer-scoped override (classes on `<InputGroup>` in `Composer.tsx:1521` or on the row) avoids that (inferred).
- Theme options: `system | prism | light | dark` (`ThemeProvider.tsx:11`); `system` resolves to light or dark, so there are 3 rendered themes to check: light, dark, prism.
- AC5 tension: the shadcn primitive itself uses `dark:` overrides (`input-group.tsx:17`, `textarea.tsx:10`). The convention bans *new* manual dark overrides, so the fix should go through tokens or semantic utilities (inferred).

## Reproduction
Scratch server per `.agents/skills/verify/SKILL.md`, using the tracked `master` bundle (tree clean; `bun run web:build` was not run so no tracked files were touched). `~/.pbi-agent` does not exist in this environment, so I used an empty scratch session DB and a scratch config (`PBI_AGENT_INTERNAL_CONFIG_PATH`) with a dummy `generic` provider and profile `scratch` pointing at `http://127.0.0.1:9`. No turns were sent and no tokens were spent. There is no STT provider, which is the default for a fresh install. Scratch dir: `/private/tmp/claude-501/-Users-drod--claude-spares-spare-O0jsS3/7df4170f-86b4-4a94-9566-81db7e7a17e8/scratchpad/gh473/` (`sessions.db`, `config.json`, `web.log`, `measure.js`). Port 7473, route `/sessions` (new-session composer), viewport 1024 px. I switched themes by setting `data-theme`/`.dark` and `localStorage pbi-agent-theme`, and injected a style that disables transitions while measuring. Afterwards I stopped the server (`lsof`/`pgrep` both empty), reset the theme to `system` and closed the tab.

Method (`scratchpad/gh473/measure.js`, inlined via `javascript_tool`): computed colors were resolved through canvas, alpha was composited over the ancestor background, group `opacity` was composited over the surround, and WCAG 2.x relative luminance was used. "sim-stt" means the mic `disabled` attribute was removed in the DOM, which simulates a configured STT provider (the shipped enabled look). "sim-disabled" means the textarea `disabled` attribute was set in the DOM, which simulates the real disabled composer. Hover was taken with a real pointer hover: values and pixels are identical to idle in every theme, so there is no hover state.

```text
state                      theme  opacity groupBg  border   text:bg  placeholder:bg  border:surround  bg:surround  focusRing:surround
idle empty (as shipped)    light  0.5     #f0f3f7  #e8ecf2  3.17     1.82            1.13             1.07         -
focus empty (as shipped)   light  0.5     #f0f3f7  #8faff4  3.17     1.82            2.10             1.07         1.42
idle empty sim-stt         light  1       #f8fafc  #d7dee8  17.06    4.55            1.29             1.00         -
focus empty sim-stt        light  1       #f8fafc  #2563eb  17.06    4.55            4.94             1.00         2.10
with text, focused         light  1       #f8fafc  #2563eb  17.06    4.55            4.94             1.00         2.10
sim-disabled (textarea)    light  0.5     #f0f3f7  #e8ecf2  3.17     1.82            1.13             1.07         -
idle empty (as shipped)    dark   0.5     #19191b  #1d1d1f  4.55     2.37            1.18             1.13         -
focus empty (as shipped)   dark   0.5     #19191b  #55555b  4.55     2.37            2.69             1.13         1.49
idle empty sim-stt         dark   1       #151516  #313132  17.54    7.14            1.52             1.09         -
focus empty sim-stt        dark   1       #151516  #a1a1aa  17.54    7.14            7.76             1.09         2.70
sim-disabled (textarea)    dark   0.5     #19191b  #1d1d1f  4.55     2.37            1.18             1.13         -
idle empty (as shipped)    prism  0.5     #192034  #1c2438  3.81     3.11            1.19             1.14         -
focus empty (as shipped)   prism  0.5     #192034  #5c6d93  3.81     3.11            3.56             1.14         1.78
idle empty sim-stt         prism  1       #161d31  #2d3449  12.97    9.83            1.50             1.11         -
focus empty sim-stt        prism  1       #161d31  #adc6ff  12.97    9.83            10.83            1.11         3.56
sim-disabled (textarea)    prism  0.5     #192034  #1c2438  3.81     3.11            1.19             1.14         -
surround (bg-background): light #f8fafc, dark #09090b, prism #0b1326
```

WCAG AA verdict on the baseline:
- As shipped (no STT): it fails everywhere. Text is 3.17, 4.55 and 3.81; the placeholder is 1.82–3.11 (below 4.5); the boundary is 1.13–1.19 (below 3); the focus border is 2.10 / 2.69 / 3.56 (only prism reaches 3:1). The enabled state cannot be told apart from disabled (AC4 fails).
- Enabled (STT configured, or text typed): text and placeholder pass (the light placeholder is a marginal 4.55). The idle boundary fails in every theme (1.29 / 1.52 / 1.50). The focus border passes (4.94 / 7.76 / 10.83). The focus ring alone is below 3:1 in light and dark (2.10 / 2.70), but the border carries focus. The background does not separate from the page (1.00–1.11) or from cards (1.02–1.05). There is no hover state.

Screenshots (`.agents/factory/tasks/gh-473/baseline/`, 18 files: zoomed 760×70 composer crops as `.png`, full 800×600 viewport as `.jpg`):
- `{light,dark,prism}-idle-empty.png`, `-hover-empty.png`, `-focus-empty.png`: the as-shipped dimmed state.
- `{light,dark,prism}-idle-empty-sim-stt-enabled.png`: the enabled look without the dimming bug.
- `{light,dark,prism}-disabled-sim.png`: the disabled state (it matches idle-empty).
- `light-full-with-text-focus.jpg`, `dark-full-idle.jpg`, `prism-full-idle.jpg`.

Not reproduced: a real `textarea disabled` state (needs an ended or unavailable session; I simulated it via the DOM) and timeline cards next to the composer (no session content; card contrasts were computed from the tokens).

## Unknowns
- Whether the reporter has an STT provider configured. If not, the opacity bug is what they see. The planner can settle this: fix both the `has-disabled` scoping and the idle boundary, since both fail AC1–AC4 independently.
- Scope of the fix: change the shared `InputGroup` primitive (`has-disabled` → `has-[[data-slot=input-group-control]:disabled]`, plus a hover style), which also changes the sidebar search and dashboard filters, or override in the composer only. Changing the primitive also diverges from upstream shadcn. The planner or plan gate can decide; the out-of-scope note in `task.md` leans toward composer-only plus whatever tokens require.
- Exact visual treatment (raised `bg-card` vs `bg-background`, stronger `--input`, shadow such as `--shadow-sm`/`--shadow-md`, hover `border-ring/…`). The light `--input`/`--border` (#d7dee8) is 1.29:1, so a 3:1 boundary needs a darker border token, or a composer-specific one, around #8a94a6 or darker on #f8fafc (inferred). Raising the global `--border`/`--input` would restyle every input and card, so it needs a deliberate choice; the planner can settle it.
- Whether the state borders (shell `chart-4`, processing `primary/40`, recording `destructive/50`) must also meet 3:1. They are not in the acceptance criteria; the planner should keep them distinguishable.
- Dirty tree: only `TODO.md` (conductor) and this task folder are dirty, which does not overlap the task scope. No unpushed commits.

## Scope estimate
- Surfaces: frontend (plus the tracked bundle `src/pbi_agent/web/static/app` rebuilt with Bun 1.4.4).
- Likely files: `webapp/src/components/session/Composer.tsx` (InputGroup className), possibly `webapp/src/components/ui/input-group.tsx`, `webapp/src/styles/tokens.css` (maybe a composer/input-border token per theme), `webapp/src/components/session/Composer.test.tsx` (a test that an enabled composer with a disabled mic is not marked disabled, e.g. a `data-*` hook or class assertion), and the rebuilt bundle.
- Size: about 3–5 source files and 20–80 changed lines, plus bundle churn (generated).

## Risk and profile
- risk: normal — no trigger is hit (no API contract, provider, DB, CI or dependency change; the diff is well under 15 files / 500 lines, excluding the generated bundle).
- profile: keep `build` — it is a visual enhancement with token and state changes. The opacity side effect arguably makes this a bug, but `build` is already the strictest type.

## Verdict
intake: proceed — reproduced with measured baselines and screenshots in all 3 themes; the root cause is identified (`has-disabled` dims the enabled composer when the mic is disabled, plus a weak idle boundary and no hover); the remaining choices are design and scope decisions the planner can make.
