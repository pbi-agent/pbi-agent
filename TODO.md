# Workspace in the footer

- [x] Read the footer, workspace switcher and connection code; cause of each complaint known.
- [x] Connection dot removed; notices above the chat still tell about problems.
- [x] Footer names the workspace at all times, and its own menu switches to another one.
- [x] Project folder or worktree in a separate menu, after the examples from other apps.
- [x] Tests for naming, switching, failed switches and a worktree choice left behind pass.
- [x] Fixed: names cut by a rounding error; workspace name lost on phones.
- [x] Live check in the built app: wide, narrow, light, dark, sidebar open and closed.
- [x] Web checks, quality gate, docs and bundle builds pass.
- [x] `docs/web-ui.md` and memory updated.

## Server crashes on the user's session database

- [x] Reproduce with a copy: `feat/scheduled-tasks` added columns to `sessions` that this branch does not know.
- [x] Sessions load again through a fix marked TEMPORARY, in one place.
- [ ] Later: delete `_session_record` once `feat/scheduled-tasks` is merged.
- [x] Live check with a copy of the real database.
- [x] Full Python checks and quality gate.

## Worktree switch

- [x] Menu reduced to a **Worktree** switch, plus existing worktrees if there are any; no settings link.
- [x] One worktree icon in footer, menu, sidebar and settings.
- [x] Tests, checks, builds and live check pass.
- [x] Changes list: the button that leaves a file out no longer covers the line counts; measured in the built app.
