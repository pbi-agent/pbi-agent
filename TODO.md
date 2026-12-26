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

## Pull request checks

- [x] Ask the server every 15 seconds while checks run (was 10).
- [x] Failed checks link to their page; several open as a list; tests pass.
- [x] Checks, builds and live check pass.
- [x] Fixed: the page crashed when Markdown was colored next to Python or TypeScript; test fails without the fix, repeated loads in the built app.

## Links after git steps

- [x] Decide which steps deserve a link: push, pull request steps, checks, earlier commits, the branch.
- [x] Server: web addresses for known kinds of servers, without credentials; tests pass.
- [x] UI: a button leads to the result until the next step; tests pass.
- [x] Docs, API types and memory updated.
- [x] All Python and web checks, builds and live check pass.
- [x] **Fix** next to a failed check puts the task into the prompt box, also when the check is not required.

## Changes list

- [x] `A` and a button fold or unfold all files; tests pass.
- [x] `G` and a button switch between a folder tree and a flat list, remembered; page and list share one order; tests pass.
- [x] Fixed: with folded files, the second one was highlighted instead of the first.
- [x] Checks, builds and live check pass.
- [x] A click on a file in the list unfolds it, also after all were folded; tests pass.

## Running and failed checks

- [x] Running checks show next to failed ones, and the merge waits for them instead of naming the failure; tests pass.
