# Workspace panel redesign

- [x] Study the right panel and its tabs; list the problems.
- [x] Decide the design: one card with a tab line and a status line, Diff/Full as one document, full mode, `Esc` steps back.
- [x] Server: return a whole file with its changes, follow renames, list changed files with line counts; Python tests pass.
- [x] Diff model: parse, fold, pair changed lines and mark changed words; unit tests pass.
- [x] Code view: syntax colors, line numbers, wrap, Diff ↔ Full unfolding, side-by-side; checked in the browser.
- [x] Panel frame: animated tabs, full mode, `Esc`, remembered width; page tests pass.
- [x] Files tab: explorer next to the document, fuzzy search, keyboard; tests pass.
- [x] Changes tab: all changed files in one scroll, viewed marks, change navigation; tests pass.
- [x] Comment on code: selected lines go to the message box; tests pass.
- [x] Todo, Tasks and Terminal in the new frame; existing behavior tests pass.
- [x] Status line: panel buttons and change count open the new tabs.
- [x] Docs, `MEMORY.md` and `web.md` updated; docs build passes.
- [x] All web and Python checks, quality gates and the bundle build pass.
- [x] Live check in dark, light and Prism, narrow window, reduced motion.
- [x] First opening shows its content at once instead of a 0.3 s placeholder; measured in the built app.
- [x] Read the whole change once more and rerun the checks. Fixed: changes in a subfolder workspace, lost quick jumps, inexact long jumps, reloading every diff on each write, side by side on narrow panels.
- [x] Verify the built app in a scratch server before the commit, with one live agent turn. Fixed: unwrapped lines scrolled sideways, color of linked lines in the diff, letters lost right after `/`.

## Git workflow design

- [x] Map the existing git support and how git is used in this repository; numbers in the design.
- [x] Try the needed git operations in a throwaway repository; time a restore point on a clone.
- [x] Design the git workflow: the line, the dock, branches, conflicts, server and phases.
- [x] Clickable prototype; every path driven in headless Chrome at 1440, 663 and 390 px, dark, light, Prism and reduced motion.
- [x] Make the design generic: steps follow from the repository, project commands take over steps, two settings.
- [x] Prototype with eight kinds of repository; every setup driven in headless Chrome.
- [x] Approve the design, then build step 1 (commit and undo).

## Git step 1: commit and undo

- [x] Read the server, panel, settings and one-shot model code it plugs into.
- [x] Server: history, commit of chosen files, take back, discard, undo, start a repository; tests pass.
- [x] Server: same-origin check for routes that write; tests pass.
- [x] Server: commit message from changes, chat and project style; tests pass.
- [x] Setting: model for commit messages, or none; tests pass.
- [x] Changes tab: commit box with message, leave files out, undo; tests pass.
- [x] Changes tab: latest commits and their changes; tests pass.
- [x] Changes tab in a folder without git; tests pass.
- [x] Docs, design status and memory updated; docs build passes.
- [x] All web and Python checks, quality gates and the bundle build pass.
- [x] Live check in a scratch workspace with real messages. Fixed: `Esc` did nothing after picking a commit in a narrow panel.
- [x] Verify before the commit: refusing hook, handover to the agent, take back. Fixed: `⌘Enter` was ignored until the history had loaded.

## Git step 2: branches, push, get new commits

- [x] Server: list, switch, create and delete branches; files that clash can wait on their branch; tests pass.
- [x] Server: no switching while an agent works in the workspace; tests pass.
- [x] Server: push, get new commits, catch up with the main branch; clear reasons when it fails; tests pass.
- [x] Branch switcher under the chat and in Changes; tests pass.
- [x] Commit box: push, commit and push, get new commits, ways out of trouble; tests pass.
- [x] Docs, design status and memory updated; docs build passes.
- [x] All web and Python checks, quality gates and the bundle build pass.
- [x] Live check with a server repository, a protected branch and a second clone, also at 390 px. Fixed: branch and message overlapped on phones, a solved problem stayed on screen after moving commits, a new branch was named after a merge commit.

## Worktree sessions

- [x] Commit step 2 after a live check in a scratch repository.
- [x] Find where the server and the web app use the workspace folder; decide the design.
- [x] Server: a chat can have its own git worktree; create, remove, resume; tests pass.
- [x] Server: files, git, mentions, terminal, shell and agent turns run in the folder of the chat; tests pass.
- [x] Setting: where new chats work; tests pass.
- [x] New-chat option in the web app, folder shown on the chat, delete dialog; tests pass.
- [x] Files, Changes, terminal and links of the web app follow the folder of the chat; tests pass.
- [x] Docs, design status and memory updated; docs build passes.
- [x] Live check: a real agent turn, terminal, commit, bringing it into the project folder and deleting the session, next to a session in the project folder.

## Git step 3: requests and project commands

- [x] Server: read, open and merge pull requests through `gh`; tests pass.
- [x] Server: `step:` in project commands; tests pass.
- [x] Commit box: request, checks, merge, project commands; tests pass.
- [x] Docs, design status and memory updated; docs build passes.
- [x] All web and Python checks, quality gates and the bundle build pass.
- [x] Live check with a stand-in for `gh`: push, open, wait for checks, merge, back to the main branch.

## Delete idle sessions

- [x] Find why an idle session counts as running: its worker waits for the next message.
- [x] Close idle chats before deleting, keep working ones; tests pass.
- [x] Python checks, quality gates and all Python tests pass.
- [x] Live check: delete a used session and its worktree, refuse a working one.

## Worktrees without a branch, clearer picker

- [x] Read the commit, branch and picker code; decide the design.
- [x] Server: a new worktree has no branch and starts from any branch; existing worktrees are listed; tests pass.
- [x] Server: the first commit creates a branch with a suggested name; tests pass.
- [x] Web: one list for project folder, new and existing worktrees; "from branch" button; tests pass.
- [x] Web: branch name in the commit box, also before push; tests pass.
- [x] Docs, design status and memory updated; docs build passes.
- [x] All web and Python checks, quality gates and the bundle build pass.
- [x] Live check of the whole flow in light, dark and 390 px, with real messages. Fixed: undo lost the suggested branch name.

## Footer in one row

- [x] Read the footer parts; decide what goes first when space runs out.
- [x] The footer measures itself and shortens in steps until it fits; tests pass.
- [x] Live check from 320 px to wide, sidebar and panel open or closed, long names.
- [x] All web checks, quality gates and the bundle build pass.
- [x] While the open sidebar leaves the chat too narrow, the sidebar takes the whole window; tests pass.
