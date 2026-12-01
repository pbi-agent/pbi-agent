build: checks-pass

# Build B — gh-475 frontend

Scope: this covers plan.md "Group B — frontend" only. Group A (backend) was already in the working tree and was not touched or reverted. Group C (docs) was not done.

Dirty before this group started (not mine): `TODO.md`, group A's Python, test and `api-types.generated.ts` changes, and `.agents/factory/tasks/gh-475/`.

## Changed files
- `webapp/src/components/session/BackgroundTasksPanel.tsx` (rewritten)
  - New props: `expanded?: boolean` and `onToggleExpand?: () => void`. Exported `groupTasks(tasks)` returns `{ running, finished }`, each sorted by `last_activity_at` desc, then `started_at` desc, then `task_id`. Exported `FINISHED_PAGE_SIZE = 10`.
  - Header: the title, an expand/restore button (`Maximize2Icon`/`Minimize2Icon`, labels "Expand background tasks panel" / "Restore background tasks panel size", `aria-pressed`), and close. The "N running · M finished" summary line is gone, and there is no clear or trash action.
  - Groups: two `Collapsible` groups, labelled "Running (n)" and "Finished (n)" in their accessible names, each with a chevron and the count beside the label. Running starts open and Finished starts closed. An empty group is not rendered. `Empty` shows "No tasks yet" / "Shell commands the agent runs and background sub-agents appear here."
  - Rows: compact single line using `rounded-md bg-muted/50 hover:bg-muted`, with no border.
    - Shell rows have a leading chevron that toggles output. Sub-agent rows with an id show `BotIcon` and a trailing chevron, and navigate to the sub-agent.
    - The title is the intent, or the command in mono. Either is truncated, with `title` set to the full command.
    - `Badge variant="outline" size="meta"` reads "Background" when `mode !== "foreground"`.
    - An outcome badge appears only for failed ("Failed · exit N"), killed or timed_out.
    - Duration sits on the right (`tabular-nums`, live via `useNow`).
    - Running rows have an icon-only ghost `SquareIcon` stop button with `aria-label="Stop <title>"`.
  - Expanded shell detail: the task id, the mode and the exit code on one line, then Input/Output/stderr as before. The 1 s refresh effect is kept.
  - Finished shows 10 rows, then a `Button variant="link" size="sm"` "Show more" that reveals the rest.
- `webapp/src/components/session/SessionPage.tsx`
  - Adds `usePanelRef()` on the `session-files` panel and a `sidePanelExpansion` state of `{ panel, restoreSize }`.
  - The toggle stores `getSize().asPercentage` and calls `resize("70%")`. Toggling again restores the stored size.
  - The expansion is dropped during render (the React "adjust state while rendering" pattern, so no set-state-in-effect) when its panel closes, is hidden on a sub-agent route, or is replaced. When the side panel stays mounted for another view, an effect restores the previous size.
  - The topbar running dot and tooltip count now include only running tasks with `mode !== "foreground"`.
- `webapp/src/components/session/BackgroundTasksPanel.test.tsx`: rewritten, now 20 tests. Fixtures include `mode` and `last_activity_at`.
- `webapp/src/components/session/SessionPage.test.tsx`: 3 tests added. One covers expand, restore and close-then-reopen, checking that the composer node is the same throughout. The other two (parametrized) check that the topbar dot ignores a running foreground task and shows for a background one.
- `src/pbi_agent/web/static/app/**`: rebuilt with Bun 1.4.4. `index.html` and 6 JS chunks were renamed; the CSS is unchanged because every class was already in the bundle.

`webapp/src/types.ts`, `api.ts`, `store.ts` and `events.ts` are unchanged. `BackgroundTask = BackgroundTaskModel` already carries `mode?` and `last_activity_at` from group A's regenerated types.

## Check evidence
```text
$ bun run test:web
 Test Files  63 passed (63)
      Tests  963 passed (963)

$ bun run lint
$ eslint webapp/src webapp/vite.config.ts        (no output, exit 0; includes shadcn/no-restyle, no-raw-colors)

$ bun run typecheck
$ tsc -p webapp/tsconfig.json --noEmit           (no output, exit 0; group A's expected fixture error is resolved)

$ bunx bun@1.4.4 run web:build                   (run twice)
✓ built in 485ms   (usual >500 kB chunk warning only)
git status --short after run 1 vs run 2: IDENTICAL
```
Python was not touched in this group, so no pytest or ruff run was needed.

## Live verification (verify skill, scratch server)
```text
Scratch: $S=<scratchpad>/verify, fresh $S/sessions.db, empty $S/ws
Server: PBI_AGENT_SESSION_DB_PATH=$S/sessions.db uv run --directory $S/ws --project <repo> pbi-agent web --port 7446 --no-open  (started after the rebuild)
Session: POST /api/sessions -> e6c913ad50ba400c98e3537a33578d13 (profile worker-nano)
One turn: two parallel shell calls, foreground "Count to three then fail" (for i in 1 2 3; echo; sleep 1; exit 2) and run_in_background "Sleep in background" (sleep 45)
Dark, t≈4s: header "Background tasks" + expand + close; "Running 2": "Count to three then fail" (no badge, 2s, stop icon), "Sleep in background" (Background badge, 2s, stop icon)
Dark, t≈8s: "Running 1" (background sleep), "Finished 1" collapsed; expanded -> "Count to three then fail  [Failed · exit 2]  3s"
Expanded row: "bg-80153277 · foreground · exit 2", Input = command, Output = "1 2 3"
Expand (viewport 1024): panel width 487.5 -> 682.5 (aria-pressed true) -> restore 487.5, label back to "Expand background tasks panel"
Light (pbi-agent-theme=light, reload): tasks restored from snapshot; Running 1 / Finished 1 with the same badges; tokens render correctly (outline badge, muted rows, destructive Failed badge)
Cleanup: theme reset to "system"; kill PID; port 7446 free; pgrep shows no server; browser tab closed. No screenshots or scratch files in the repo.
```
Not exercised live: Show more (needs more than 10 finished tasks), output-driven reordering, and stop from the panel. Stopping would deliver a `background_result` and could wake the model for another paid turn. All three are covered by unit tests, and group A covers the backend kill route.

## Acceptance criteria coverage (group B part)
| AC | Evidence |
| --- | --- |
| 1 | Live: the foreground row showed under Running, then under Finished. Backend tests are in group A. |
| 2 | Panel test "marks background rows and leaves foreground rows unmarked"; sub-agent navigation test checks the badge; live dark and light. |
| 3 | Panel test "opens Running and collapses Finished with counts, and toggles both"; `groupTasks` parametrized Finished membership (completed/failed/killed/timed_out); live. |
| 4 | Panel test "shows outcome badges with exit codes and no badge for a success"; live "Failed · exit 2". |
| 5 | `groupTasks` ordering test; "moves a running task to the top when its activity is newer" (rerender); "orders finished tasks with the most recently ended first". |
| 6 | Panel test "pages finished tasks behind Show more" (12 → 10 → 12). |
| 7 | Panel test "has expand and close header actions and no clear action"; SessionPage "expands and restores … without remounting the chat"; live widths 487.5 → 682.5 → 487.5. |
| 8 | Panel test "renders compact rows: title, duration and an icon-only stop on running tasks" plus "shows no stop control on finished rows"; live view against the issue screenshot. |
| 9 | Panel tests for shell output expand, sub-agent navigation, failed sub-agent stored output, stop → `onKill`, live elapsed ticking (fake timers), empty state; SessionPage toggle test still passes; live output expand. |
| 10 | `bun run lint` clean (shadcn rules, semantic tokens only, no `dark:`/raw colors/`space-*`); live light and dark. |
| 11 | Frontend checks above pass. Docs are group C. |

## Assumptions (provisional)
- Implementation:
  - The stop button uses `size="icon-xs"`, not the plan's `icon-sm`, so rows stay compact like the screenshot. Switching back is a one-word change.
  - Rows use a muted fill (`bg-muted/50`, `hover:bg-muted`) instead of being fully flat, because the reference shows filled rows. There is still no border or `Card`.
  - The expand button is always rendered and is disabled when no `onToggleExpand` is passed.
  - A missing `mode` counts as background, which matches the schema default.
- Behaviour:
  - Collapsed groups unmount their rows (Radix default). Open shell-row state is kept in panel state, so reopening a group keeps the row expanded.
  - After a panel switch, the side panel goes back to its pre-expand size. After close and reopen, it starts at the default 50%.

## Follow-ups and think-ahead
- The stop icon is an outline square. The reference shows a filled square on a muted chip. If design wants that, add `fill-current` to the icon, but check `shadcn/no-restyle` first.
- To check Show more live cheaply, run one turn of about 12 quick foreground `echo` calls.
- Candidate memory note: "Side-panel expand in SessionPage uses `usePanelRef` + `resize('70%')` and a stored restore size; expansion state is dropped during render when the visible side panel changes (avoids react-hooks set-state-in-effect). [verified 2026-12-01]"

## Unrelated dirty files
`TODO.md` (conductor). Group A files are listed in build-a.md.
