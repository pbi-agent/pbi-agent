build: checks-pass

# Build C — gh-475 docs

Scope: plan.md "Group C — docs" only. Groups A and B were already in the working tree and were not touched.

Dirty files at start that belong to other stages or the conductor: `TODO.md`, group A and B source, test and bundle files (see build-a.md and build-b.md), `.agents/factory/tasks/gh-475/`.

## Changed files
- `docs/web-ui.md`: new `### Background tasks panel` under `## Sessions`, placed after `### Session titles`. It covers:
  - what is listed (every main-agent shell command, background and handed-over shell tasks with the same row kept, background sub-agents) and what is not (`!command`, shell calls inside sub-agents);
  - the topbar dot, which counts background work only;
  - Running (expanded) and Finished (collapsed) groups with counts and toggles, and Finished membership (completed, failed, killed, timed out);
  - newest-activity-first ordering (start, latest output, end), and that sub-agent rows move only on start or end;
  - Show more after 10 finished rows;
  - row content: intent or command, live duration, Background badge, outcome badges with exit code for failures, no badge on success, a stop button (interrupts a normal command, kills a background task), shell row expansion (task id, mode, exit code, command, stdout and stderr), and sub-agent navigation;
  - expand/restore and close in the header;
  - lifetime: in memory for the live session, shown again after a page reload, not saved with history, up to 50 finished normal commands kept.

Behaviour was checked against `webapp/src/components/session/BackgroundTasksPanel.tsx`, `SessionPage.tsx` (topbar dot, `mode === "background"`), build-a.md (retention of 50, kill dispatch through `request_tool_interrupt`) and build-b.md (the live reload restored tasks from the snapshot).

`docs/tools.md` (shell and `background_task` sections) was reread. It describes only the model side and does not mention the panel, so it is unchanged. No changelog edit (release-owned). No Python fence was added.

## Checks
```text
$ bun run docs:build
vitepress v1.6.4
✓ building client + server bundles...
✓ rendering pages...
build complete in 2.03s.
```
Result: pass. `git status --short docs/` shows only `M docs/web-ui.md`.

## Contradictions left
None found. The only other panel mentions are in `docs/changelog/v0.42.0.md`, `v0.47.0.md` and `v0.59.0.md`. They are historical release notes, so they were left as written.

## Assumptions (provisional)
- The user-facing term for a foreground task is "normal command", with "background" for the rest, matching the badge. If reviewers prefer "foreground", it is a wording swap.
- The doc says the expand button "widens the panel next to the chat" and does not give the 70% figure, so a layout tweak will not make the doc stale.

## Follow-ups
- Think-ahead: once the bundle ships, a screenshot of the panel could go next to this section. It was left out because docs pages here do not use UI screenshots.
