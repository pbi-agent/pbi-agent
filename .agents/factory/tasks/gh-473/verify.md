# Verify: gh-473

Run by the conductor on the working tree after both reviewer loops were clean (review-2, quality-2), on 2026-12-01.

## Validation

```text
bun run test:web                      -> 945 passed (945), exit 0 (run after fix-2)
bun run lint                          -> exit 0
bun run typecheck                     -> exit 0
bunx bun@1.4.4 run web:build          -> exit 0; bundle file set identical before and after the rebuild (no drift)
uv run ruff check .                   -> All checks passed
uv run ruff format --check .          -> 638 files already formatted
uv run basedpyright                   -> 0 errors, 0 warnings, 0 notes
HOME=<scratch> uv run pytest --maxfail=50 -> 1 failed, 2711 passed, 11 skipped
```

- The one pytest failure is `tests/cli/test_sessions.py::DefaultWebCommandTests::test_main_run_with_session_id_uses_saved_session_directory`. It compares a temp path under `/var/folders/.../T/` with the stored session directory, which is lowercased (`.../t/`). The task changes no Python file (`git diff master -- '*.py'` is empty), so the result is the same on `master` in this environment. Not caused by this task; reported as a follow-up. Not rerun on a clean checkout.
- Earlier in the build stage `bun run test:web` failed 2 of 6 runs (one unhandled error, one `SessionPage.test.tsx` linked-line test). Neither recurred in the 3 later runs (after fix-1, after fix-2). Recorded in the `task.md` stage log.
- `bun run docs:build` not run: no docs change (reason in `build.md`).

## Live check (verify skill, scratch server)

Full check, because fix-2 changed `Composer.tsx` after the live check in `build.md`.

- Server: port 7473, scratch `sessions.db` and `config.json` from the build stage (`scratchpad/gh473/`, dummy provider, no speech-to-text provider, so the mic button is disabled). Served bundle `index-BCYmIZfQ.js` / `index-AYvwIl-6.css`. Route `/sessions`, no turns sent. Stopped by PID file afterwards; port 7473 free; theme reset to `system`; tab closed.
- Method: the conductor's own script (not the build script). Computed colors resolved through a canvas, alpha composited over the ancestor background, WCAG 2.x contrast. Hover by real pointer, focus by real click, idle after `blur()`. Disabled simulated by setting `textarea.disabled` in the DOM. The disabled rows below do not composite the 0.5 group opacity into the ratios; only the opacity value is used.

```text
state         theme  variant opacity mic-disabled text   placeholder edge-vs-page surface-vs-page
idle          light  raised  1       yes          17.85  4.76        3.38         1.05
hover         light  raised  1       yes          17.85  4.76        6.53         1.05
focus         light  raised  1       yes          17.85  4.76        4.94         1.05
sim-disabled  light  raised  0.5     yes          -      -           -            -
idle          dark   raised  1       yes          17.54  7.14        5.14         1.09
hover         dark   raised  1       yes          17.54  7.14        9.33         1.09
focus         dark   raised  1       yes          17.54  7.14        19.06        1.09
sim-disabled  dark   raised  0.5     yes          -      -           -            -
idle          prism  raised  1       yes          12.97  9.83        4.35         1.11
hover         prism  raised  1       yes          12.97  9.83        7.52         1.11
focus         prism  raised  1       yes          12.97  9.83        10.83        1.11
sim-disabled  prism  raised  0.5     yes          -      -           -            -
```

All values equal the ones in `build.md`. The composer has a shadow (`box-shadow` not `none`) in all three themes.

## Acceptance criteria

| # | Criterion | Evidence | Result |
| --- | --- | --- | --- |
| 1 | Enabled input distinct from background and cards | Opacity 1 with the mic disabled in all themes (was 0.5); edge against the page 3.38 / 5.14 / 4.35; shadow present; white surface on the light page. Against a card: `build.md` (3.41 / 5.07 / 4.19), not re-measured. | pass |
| 2 | WCAG AA in every theme | Text 17.85 / 17.54 / 12.97 and placeholder 4.76 / 7.14 / 9.83 (≥ 4.5); idle edge 3.38 / 5.14 / 4.35 (≥ 3). | pass |
| 3 | Clear hover and focus states | Hover edge 6.53 / 9.33 / 7.52, focus edge 4.94 / 19.06 / 10.83; both differ from idle in every theme. | pass |
| 4 | Enabled and disabled distinct | Opacity 1 enabled, 0.5 when the textarea is disabled, in all themes. | pass |
| 5 | Consistent with the interface | `bun run lint` (includes `shadcn/no-restyle`) clean; diff uses semantic tokens only, no new `dark:` class; confirmed by both reviewers. | pass |
| 6 | Before and after screenshots on the PR | Files exist in `baseline/` (18) and `after/` (16). Attaching them is a release step and depends on the human's choice at the release gate. | pending release |

verify: pass
