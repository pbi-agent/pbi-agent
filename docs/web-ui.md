---
title: 'Web UI'
description: 'Browser-based sessions, navigation, settings, and interactive workflows in pbi-agent.'
---

# Web UI

Running `pbi-agent` without a subcommand starts the browser UI:

```bash
pbi-agent
```

The web UI is the default interactive workspace. It combines live chat sessions, local shell execution, saved configuration, Kanban task automation, and observability in one local FastAPI/Vite app.

## Primary navigation

| Area | Purpose |
| --- | --- |
| Sessions | Start or resume agent conversations, use `@file` mentions, upload images, run shell commands, and inspect run history. |
| Kanban | Manage task cards across configurable workflow stages and start automated task runs. |
| Scheduled | [Run prompts by themselves](/scheduled-tasks) at set times and follow their history. |
| Dashboard | Review run observability, cost/token totals, duration, errors, and provider/model breakdowns. |
| Settings | Configure your global profile, providers, model profiles, speech-to-text, account auth, and project skill/command installs. |

If provider setup is incomplete, the app sends you to **Settings** first so you can create a provider and model profile.

## Sessions

Sessions are live conversations bound to the current workspace. A session can start without a saved history record, then becomes bound once the first model turn is persisted.

Session features include:

- A session sidebar for saved and active sessions.
- A model-profile menu for choosing the runtime profile before a turn.
- A **Tool history** option in **Settings → Preferences**. It is off by default and
  remembered globally. When enabled before continuing a saved session,
  pbi-agent includes prior tool calls, tool arguments, tool results, and useful
  tool errors in the resumed model context.
- `@file` mention autocomplete for workspace files.
- Slash-command autocomplete for built-in and project commands.
- Image uploads from the image button or clipboard when the provider supports images.
- Voice dictation from the microphone when a speech-to-text provider is selected.
- Shell command mode with `!command` for local commands that do not call the model.
- A stop/interrupt control while the model is processing.
- Run history attached to the saved session.

See [Session Commands](/session-commands) for the full composer syntax reference.

### Session screen

The session title is at the top. Once a prompt has scrolled out of view, it is
repeated next to the title until you reach the next one.

The **⋮** button at the top right of the chat opens the session menu. The session
list has the same menu on each session, with the actions that do not need the
chat to be open:

| Action | Session list | What it does |
| --- | --- | --- |
| **Open in new window** | Current workspace | Shows the session in a window of its own. |
| **Pin** | Yes | Keeps the session at the top of the list. |
| **Rename** | Yes | Changes the title. |
| **Fork** | Yes | Copies the whole conversation into a new session and opens it. To fork from an earlier answer, use the fork button below that answer. As there, tool steps and usage are not copied. |
| **Conversation outline** | No | Lists your prompts. Choose one to go there. |
| **Find in chat** | No | Searches the messages on screen. `Enter` goes to the next match, `Shift+Enter` to the previous one, and `Esc` closes the field. Open the steps of a turn to search its notes too. |
| **Copy as Markdown** | Yes | Copies your prompts and their answers, without the steps. |
| **Print** | No | Prints the conversation as it is on screen, on a white background. Your browser can save it as a PDF. |

An agent's conversation has the same menu without **Pin**, **Rename**, **Fork** and **Delete**.

Each prompt starts a turn, and one line below it follows the turn from start to
end. While the agent works, this line shows what it is doing, the number of
steps so far, and the time. The newest three steps stay in view, and older ones
move into a counter you can open. When the turn ends, the steps and the notes
written along the way fold into the line, which then shows counts, time, and
cost. Click it to open them again, and click a step for its details. The answer,
errors, reports, and images always stay visible. If you have scrolled up, nothing
folds until you return to the latest message.

The ticks on the right edge stand for the prompts of the session. Hover over one
to preview the prompt, or click it to jump there.

Select text in an answer to reply to that part. **Reply** opens a comment field,
while **Go ahead**, **No go**, and **Explain** add that answer in one click. The
quote and your comment are added to the prompt box and sent with your next
message.

The progress strip appears when the agent uses the `todo` tool to update steps after your latest prompt. It names the current step above the prompt box and shows one
segment per step. Hover over a segment, tap it, or reach
it with the arrow keys to read its step. Click it to open that step in the
[Todo view](#workspace-panel). A blocked step is red. The strip goes away when
every step is done and the agent has finished, and new sessions do not show it.
The list belongs to the live session. It survives a page refresh, not a session end or server restart. Previous Todo calls remain in tool history, but resuming a session does not rebuild the list.
**Settings → Preferences → Track multi-step work** sets the default for new sessions. Existing sessions keep their setting, even when resumed.
The agent needs no workspace instructions or files for tracking. Remove old checklist rules from
existing `AGENTS.md` files to avoid duplicate tracking.

The status line under the prompt box shows, from left to right:

| Item | What it shows and opens |
| --- | --- |
| Workspace, branch | The workspace, whose menu lists recent ones and opens any other folder, and the Git branch with commits to push (`↑`) and to get (`↓`). Click the branch, or press `Alt+Shift+G`, to [go to another one](#branches-and-servers). A new session also shows [where it will work](#working-in-a-git-worktree). |
| `±N` | The number of changed files. Opens [all changes](#changes) in the workspace panel, where you can commit them. |
| Files, Terminal, Tasks, Todo | The views of the [workspace panel](#workspace-panel), with the number of running tasks and the finished and total steps in the live session. They fold away while the panel is open, because it has them as tabs. |
| Context meter | The share of the context used before compaction. Opens the run history. |
| Model profile | The profile for the next turn, plus an indicator when **Tool history** is enabled. |

Toggle **Tool history** in chat or Preferences with `Control+Shift+H` on macOS or `Alt+Shift+H` elsewhere.

The agent can ask with forms and answer with charts and tables. See [Interactive Mode](/interactive-mode) and [Visuals](/visuals) for pictures of each. To turn this off or on, press `Shift+Tab` in chat or use **Settings → Preferences → Interactive mode**.

The line always stays in one row. When space runs out, it shortens long names and
turns labels into icons, step by step. On a phone, the views share one button.
Hover over a shortened name to read all of it.

In a window too narrow for both, an open sidebar covers the whole page. It closes
when you choose a session or another page, or with `Ctrl+B` (`Cmd+B` on macOS).

### Suggested next message

When the assistant finishes, a suggestion may appear as muted text inside the
empty message box. Press **Tab** in the box or click **Tab** at the end of the
suggestion to turn it into an editable draft. Neither action sends it. Edit and
send as usual, or start typing your own message to hide the suggestion.

A model writes the suggestion in a request of its own. It gets the messages of the
chat, yours and the assistant's answers, without tool calls, files or images. The
request does not become part of the chat. Its cost is on the dashboard and in the
run history, but not in the total of the session. **Settings → Prompt suggestions**
selects the model, or turns this off. Without a choice, the model of the session is
used. A small model is cheaper and guesses about as well.

### Workspace panel

The panel next to the chat shows the workspace the agent works in. Its views are
tabs, and each keeps its place while you look at another one.

| View | Opens with | What it shows |
| --- | --- | --- |
| Files | `Alt+Shift+E` | All files, and the one you open. |
| Changes | `Alt+Shift+C` | Every file changed since the last commit, in one scroll, and the latest commits. |
| Todo | `Alt+Shift+T` | The live session’s steps, with one cell per item that leads to it. |
| Tasks | `Alt+Shift+B` | What the agent [runs in the background](#tasks). |
| Terminal | `Alt+Shift+S` | A shell in the workspace. It stays connected while another tab is in front. |

Drag the gap between the chat and the panel to resize it. The width is
remembered. Press `F`, or `Alt+Shift+F` from anywhere, for **full mode**: the
panel covers the window. `Esc` goes one step back, first to the chat and the
panel side by side, then to the chat alone. In full mode, **Chat** at the top
left tells whether the agent is still working or has a question.

These keys work while the panel has the focus. Press `?` for the list of the
current view.

| Key | What it does |
| --- | --- |
| `J`, `K` | Go to the next or previous change. |
| `Shift+J`, `Shift+K` | Go to the next or previous file in Changes. |
| `D` | Switch between the changes and the whole file. |
| `P` | Show a Markdown or SVG file rendered, or go back to its text. |
| `A` | Fold all files in Changes, or unfold them. |
| `G` | List changed files by folder, or as a flat list. |
| `S` | Show both versions side by side. This happens by itself when there is room. |
| `W` | Wrap long lines, or not. |
| `C` | Comment on the change you are reading. |
| `V` | Mark the file as viewed and go on to the next one. |
| `⌘Enter`, `Ctrl+Enter` | Open the commit message in Changes, then commit. |
| `⇧⌘Enter`, `Ctrl+Shift+Enter` | Commit and push. |
| `X` | Leave the file out of the commit, or take it back in. |
| `Z` | Undo the last commit, discard, or arrival of new commits. |
| `E` | Show or hide the list of files. |
| `/` | Type part of a file name to open it. |

#### Files

A click on a file in an answer opens it here, at the lines the link names, and
gives it all the room. `E` brings back the file tree, whose width you can drag.
In a narrow panel, the tree takes the place of the file until you pick one.

A changed file has two views of the same page. **Diff** shows the changes with
three lines around them, and strips in place of the other lines. Click a strip
to unfold it. **Full** unfolds everything around the line you are reading, so
you see the file as it is now. A colored edge marks what changed: green for
added, amber for edited, and a red wedge where lines are gone. Click an amber or
red mark to see the earlier lines. The marks along the right edge show where in
the file the changes are.

#### Changes

All changed files follow each other, including new ones. The title of a file
stays in view while you scroll through it, and the ticks on the right edge lead
to the other files. Deleted files, very long changes, and folders with many
changed files start closed. If the workspace is a folder inside a repository,
only the changes in that folder are listed.

The list of files shows folders inside each other. `G` turns it into a flat list
with the path next to each name, and the changes follow the same order. The
choice is remembered. `A` folds all files, to go through the titles first.
A click on a file in the list unfolds it and goes there.

**Viewed** folds a file and counts it as done. It opens again as soon as the
file changes. While the agent is still working, new lines light up when they
arrive, and a button tells which file was just written to.

#### Commits

The line below the changes prepares a commit in any git repository, with or
without a server. `⌘Enter` (`Ctrl+Enter`) opens the message, and the same keys
commit. All changed files are included. Press `X` to leave out the file you are
reading. New files that look like secrets (`.env`, keys) or are larger than 10 MB
stay out until you add them. What you staged in a terminal stays staged.

The message starts with the chat title. Commit it as is, edit it, or choose
**Write it for me** to generate a message. The model gets the changes, your messages
since the last commit, and how the project writes its messages: lines about
commits in `AGENTS.md` and `CONTRIBUTING.md`, the commit template, and the latest
commit titles. Contents of files that look like secrets are not sent. Text you
type is never replaced. **Settings → Commit messages** selects another model
profile, or turns this off.

Git runs your hooks and signing as usual. When a hook refuses a commit, its
output is shown, and **Ask the agent to fix it** puts it into the prompt box.
If a `commit-msg` hook rejects the message, you can request a rewrite using the
hook’s feedback.

`Z` or **Undo** takes back the last commit, or brings back discarded changes, as
long as nothing was committed on top and the files were not changed since. The
**More** menu takes back the last commit wherever it was made, unless a server
has it already, and discards all included files. The arrow in the title of a file
discards only that file.

The list (`E`) shows the latest commits. Pick one to see what it changed. **Only
here** marks commits that no server has yet. `Esc` leads back to your changes.

In a folder without a repository, **Start a history** creates one, with a
`.gitignore` file for common package folders if there is none.

#### Working in a git worktree

A session normally works in the project folder. It can also have a git worktree:
a copy of the project with files of its own. Several sessions can then work at
the same time without touching the files of each other or yours.

Choose before the first message, in the menu next to the workspace under the prompt box:

| Choice | Where the session works |
| --- | --- |
| **Worktree** off | In the project folder: on your files, on the branch they are on. |
| **Worktree** on | In a new worktree, a clean copy. **from** next to it picks the branch that it starts from, `Alt+Shift+G` opens that list. Changes that are not committed stay in the project folder. |
| **Go on in a worktree** | Where another session worked before, with its branch and its changes. |

`Alt+Shift+W` also turns **Worktree** on and off. **Settings →
New sessions** sets what new sessions start with; the default is the project
folder.

A new worktree has no branch yet, because nobody knows at the start what the work
will become. The first commit starts one. The commit box suggests a name from the
changes, in the style of the branches and written rules of the project. Type
another name, or clear the field to stay without a branch. **Undo** takes the
branch away together with the commit. If the agent commits by itself, **Name the
branch** is the next step, since pushing needs one.

Everything of that session happens in its worktree: the agent and its
sub-agents, shell commands, background tasks, the terminal, files, changes,
branches, commits, and pull requests. A fork icon marks it in the sidebar and
under the prompt box. A session keeps the place it started with, and a fork
shares the worktree of the original.

To bring the work back, push it and open a pull request, or use **Add to** the
branch of the project folder in the **More** menu of the Changes view. Without a
server, that is the next step after a commit.

Deleting a session also deletes its worktree, but never work: a worktree with
files that are not committed stays unless you tick the box, and commits that are
nowhere else always stay. A worktree that stayed is still in the list for new
sessions.

Worktrees are in `~/.pbi-agent/worktrees/`. They contain what git tracks, so
ignored files such as `.env` or installed packages are missing at first. Hooks
that you trust in the project are trusted there too. Worktrees need a repository
with at least one commit and are not available in the sandbox.

#### Branches and servers

`Alt+Shift+G`, or a click on the branch under the prompt box, opens one field
that finds or creates a branch. It searches names and the latest commit titles.
Type a new name to start a branch from the main branch or from where you are.

Changed files come along. If a file is different on the other branch, you can
leave all changed files where they are. They come back by themselves when you
return, and until then they are an ordinary Git stash. Branches that are already
in the main branch can be deleted together. Files are never replaced while an
agent works in the workspace, in whichever chat or task.

With a server, the button below the changes also offers the next step:
**Push** when commits are only here, and **Get new commits** when the server has
newer ones. pbi-agent pushes the current branch under its own name, and never
forces anything. Commits are only exchanged when you ask for it.

After each step that changes something on the server, a button leads to the
result:

| Step | Where the button leads |
| --- | --- |
| Push | To the new commit, to all new commits side by side, or to a new branch. Without `gh`, first to the page that the server offers, for example to open a pull or merge request. |
| Open, finish or merge a pull request | To the pull request. |

It stays until the next step. **See the branch** in the **More** menu and the
arrow next to an earlier commit lead to the server at any time. These addresses
are known for GitHub, GitLab, Bitbucket, Gitea and Forgejo, also on a host of
your own if its name says which one it is, such as `gitlab.example.com`.

**Get new commits** in the **More** menu brings in what others pushed to this
branch, and **Catch up with** the main branch what changed there. Both
fast-forward when possible. Otherwise they merge, or rebase the branch if
`pull.rebase` says so. `Z` takes the new commits out again.

When something is in the way, the message says what to do:

| Problem | Way out |
| --- | --- |
| The server has newer commits | **Get new commits**, then push again. |
| The server refuses the push, as for a protected branch | **Move to a branch** puts your commits on a new branch and takes them off this one. |
| New commits change a file that you changed too | Commit or discard that file first. |
| Both sides changed the same lines | Nothing is touched. **Let the agent settle it** puts the task into the prompt box. |
| The server asks you to sign in | **Open the terminal** and sign in there. |

#### Pull requests

For repositories on GitHub, the steps go on after pushing. pbi-agent uses the
[GitHub CLI](https://cli.github.com) and its sign-in, so no token is stored. If
`gh` is missing or not signed in, the **More** menu says so, and everything up to
pushing works without it.

1. **Open a pull request** shows a title and a description, written from the
   commits, the chat, and the template of the repository. Change them, tick
   **Draft** if it is one, and press the button again. Commits that are only here
   are pushed first.
2. One line then shows the request, its checks, and what it waits for. The checks
   lead to their page, a failed one to its own. **Fix** puts the task to settle
   conflicts, work through a review, or repair failed checks into the prompt box,
   also while you still have files to commit. Checks that still run are counted
   next to it. While the Changes view is open, the server is asked once a minute, and
   every 15 seconds while checks run.
3. **Merge** asks how: with a merge commit, as one commit, or rebased, depending
   on what the repository allows. The second press merges, unless new commits
   arrived that you have not seen.
4. **Go to** the main branch brings you to the merged state.

| It waits for | Next step |
| --- | --- |
| Failed checks | The agent gets the task to read the logs and fix the cause. |
| Requested changes | The agent gets the task to work through the review. |
| A conflict | The agent gets the task to bring in the base branch and settle it. |
| Commits of the main branch | **Catch up with** the main branch, then push. |
| A review, or maintainers who may merge | Nothing to do here. |

Tasks for the agent only fill the prompt box; you send them.

A project can replace a step with a [command of its own](/customization/commands#git-steps),
for example to follow another review process.

#### Commenting on code

Click a line number, or drag over several, and write what should happen with
these lines. You can also select text in a file, or press `C` on a change. The
comment goes into the prompt box with the file name, the line numbers, and the
code, so you can collect several comments and send them together.

### Session titles

By default, new chats use the first 80 characters of the first message as the title.
When you first turn on **Generate chat titles** in **Settings → Title generation**, the on-device model is selected. Choosing the session model or a saved profile instead sends the first message to the selected provider. Turning generation off keeps your model selection. A title you edit yourself is never overwritten.

For on-device titles, click **Download model** and confirm the size. This installs
[oot-oneliner](https://huggingface.co/oot-ai/oot-oneliner-GGUF) (about 1.1 GB,
LFM license) and [llama.cpp](https://github.com/ggml-org/llama.cpp) (13–25 MB)
under `~/.pbi-agent/title-model`. Both are pinned and verified by SHA-256.
Existing installations work without another download. Confirm again to resume an interrupted download. Until the model is ready, chats keep the first-message title.
Set `PBI_AGENT_LOCAL_TITLES=0` to disable the local option.

### Tasks

The **Tasks** view of the workspace panel lists the work the main agent runs for
the current session:

- Every shell command the agent runs, including normal commands it waits for.
- Background shell tasks, including commands handed over to the background
after `async_after_ms`. A handed-over command keeps the same row.
- Background sub-agents.

Shell commands you run yourself with `!command`, and shell calls made inside a
sub-agent, are not listed. The number on the button counts the tasks that are
still running.

Tasks are split into two groups, each with a count. **Finished** is collapsed
while something is running; click a group label to toggle it. Finished holds
completed, failed, killed, and timed-out tasks. Within each
group the most recent activity comes first: a task's start, its latest output,
or its end. A running command that prints new output moves to the top of
Running, and the most recently ended task leads Finished. Sub-agent rows move
only when they start or end. Finished shows 10 tasks at first; **Show more**
reveals the rest.

Each row shows the task's intent (or its command when there is no intent) and
its duration, which counts up live while the task runs:

- **Background** marks background shell tasks and background sub-agents. Normal
  commands carry no mark.
- Failed, killed, and timed-out tasks show an outcome badge, with the exit code
  for failures when there is one. Successful tasks show no badge.
- Running tasks have a stop button. It interrupts a normal command the same way
  as stopping the tool call, and kills a background task.
- Clicking a shell row expands it to show the task id, its mode, the exit code,
  the command, and its stdout and stderr, refreshed while the task runs.
  Clicking a sub-agent row opens that sub-agent's session.

Tasks are kept in memory for the live session: reloading the page shows them
again, but they are not saved with the session history. Up to 50 finished normal
commands are kept per session; older ones drop off the list.

## Saved sessions and resume behavior

Saved sessions appear in the Sessions sidebar. Reopening a session restores the provider checkpoint when possible; otherwise pbi-agent replays the visible history needed to continue. The session timeline shows user turns, assistant turns, local tool activity, image attachments, shell output, and run metadata.

By default, saved-session continuation sends prior user and assistant messages
without previous tool-call exchanges. Turn on **Tool history** before
submitting the next message if the agent should see previous tool calls/results
as model context. The option affects the new saved-session run that starts from
that submission; already-active live runs keep their current in-memory context.

Starting a new session resets the provider conversation state while keeping the current runtime settings.

## Settings

The Settings page manages persistent local configuration under `~/.pbi-agent/`:

- Profile stores your preferred name, role, background, collaboration
  preferences, and global instructions once for every workspace. Main agents and
  sub-agents receive this context when a new or reloaded session starts.
- Providers hold connection settings such as provider kind, API key, auth mode, endpoint URLs, and Google Cloud project/location values.
- Model profiles hold runnable model/runtime settings tied to one saved provider.
- Prompt suggestions sets whether the assistant [suggests your next message](#suggested-next-message). It is on by default.
- New sessions sets whether they start in the project folder or in a [git worktree](#working-in-a-git-worktree) of their own.
- The active default profile is used when a session or run does not specify another profile.
- Computer use shows whether the desktop is ready and sets the limits of the `computer` tool. See [Computer Use](/computer-use).
- Speech-to-text selects the saved provider used for web UI dictation.
- Appearance > Paste snippet limit sets how many characters a paste can have before the composer turns it into a snippet card (default 100, `0` turns it off). Unlike the other settings, it is stored in this browser's `localStorage`, not under `~/.pbi-agent/`. See [Pasted text snippets](/session-commands#pasted-text-snippets).
- Project skills, commands, and agents can be installed from official catalogs, GitHub sources, or server-side local paths.

Profile content becomes part of the system prompt and is sent to the model
provider used by the session. Avoid storing secrets or other information you do
not want sent to that provider.

See [Providers](/providers), [Model Profiles](/model-profiles), and
[Speech-to-text](/speech-to-text) for setup details.

## Images

For OpenAI, Google, Anthropic, and Azure-compatible image-capable endpoints, the web UI supports explicit image inputs:

- Use the image button in the prompt box to choose local image files.
- Paste images from the clipboard.
- Mention workspace images with `@path/to/image.png` in normal prompts.

Supported image formats are `.png`, `.jpg`, `.jpeg`, and `.webp`.

## Local-only commands

Some inputs are handled by the web app/session runtime without a model request:

- `!command` runs a workspace shell command.
- `/skills`, `/mcp`, and `/agents` show discovered project catalogs.
- `/reload` refreshes workspace instructions and the web file-mention cache.
- `/status` opens a visual usage report with token, cost, cache, context, sub-agent, and activity metrics without calling the model.
- `/compact` summarizes long session history for future turns.

These commands are documented in [Session Commands](/session-commands).

## Related pages

- [Kanban Dashboard](/kanban-dashboard)
- [Scheduled Tasks](/scheduled-tasks)
- [Model Profiles](/model-profiles)
- [Speech-to-text](/speech-to-text)
- [Session Commands](/session-commands)
- [Dashboard observability](#primary-navigation)
