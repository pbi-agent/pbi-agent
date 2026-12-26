# Git in pbi-agent

Status: steps 1 to 3 (commit, undo, branches, push, get new commits, pull requests on GitHub, project commands) and a worktree for each session are built, without *Split by task*. The rest is a proposal. Clickable prototype with sample data and eight kinds of repository: [git-workflow.html](git-workflow.html).

## Goal

Someone who uses pbi-agent in any project should not need another program for everyday git: see changes, commit, branch, push, and request a review where the project has one. It has to fit a solo folder without a server as well as a company with protected branches and required reviews.

## Four rules

1. **The repository decides the steps.** pbi-agent reads what is there and shows only the steps that exist. Nobody sets up a workflow.
2. **One button offers the next step.** Everything else is optional.
3. **Plain git underneath.** Hooks, signing, ignore rules and permissions apply as in a terminal. Someone else on the team can use any other tool.
4. **A team that works differently adds a project command**, not a setting.

## The steps follow from the repository

| Found | Steps shown |
| --- | --- |
| No repository | One button: *Start a history* |
| No remote | Commit |
| A remote, working on the main branch | Commit, Push |
| A remote, on another branch, host not known | Commit, Push, then the link the server printed |
| GitHub or GitLab, tool signed in | Commit, Push, Pull or Merge request, Merge |
| The same, but you may not merge (a fork, for example) | Commit, Push, request, then "Waiting for the maintainers" |
| A project command takes over a step | That step, under its own name |

Where the facts come from:

| Fact | Source |
| --- | --- |
| Main branch, whatever its name | `origin/HEAD`; if unknown, asked once |
| Where a push goes | Upstream and push remote of the branch |
| Protected branch | The server's answer to a push. Nothing is assumed before |
| Review needed, who may merge, how (merge, squash, rebase) | The host |
| Style of commit messages | The project instructions, then the latest commits |
| Text of a request | The template of the repository, if there is one |

When something is missing (no `gh`, not signed in, offline), its step disappears and the rest works. Nothing is blocked by a tool that is not there.

## Screens

All of it lives in the Changes tab and the branch name under the chat. No new tab.

**Dock.** One line below the changes with the next step: `⌘↵` does it. Above it, the steps of this repository. Clicking a later one runs everything up to it; pointing at it first says what will happen. With a single step there is no such row. `⋯` holds the rest: get new commits, discard, take back the last commit, commands of the project.

**Line.** Left of the changes: what is not committed, the commits of the branch, and where it started. Picking one shows its changes in the page that exists today, with the same keys and comments.

**Commit.** All changes, one commit, a message already written. That is the default and enough for most. Leave a file out with `X`. If the changes come from several messages in the chat, **Split by task** offers one commit for each.

**Branches** (`⌥⇧G`). One field that finds or creates. Changed files come along, as git does. Only when they clash does it ask, and offers to keep them on the old branch until you return.

**Trouble.** Always one sentence and one way out:

- Push rejected, protected branch: *Move to a branch*.
- Push rejected, someone was faster: *Get new commits*.
- Failed check or commit hook: *Let the agent fix it*. The fix comes back as a change to review.
- Conflict: both versions side by side, or the agent decides and says why.
- Sign-in needed: the command to run, in the Terminal tab.

**Undo** (`Z`). Takes back the last local action, discarding files included.

The agent writes texts and solves problems. Git commands run directly, so they are instant and cost no tokens.

## Making it fit a team

**Project commands take part.** They exist already (`.agents/commands/*.md`) and are shared through the repository. One new line in their header places them in the dock:

```yaml
---
name: send-to-review
description: Send to review
step: request      # commit, push, request or merge: runs instead of that step
---                # menu: listed under ⋯
```

This covers Gerrit, ticket numbers, changelogs, release trains or a script of the company without any of them being known to pbi-agent. A full "commit to merge" command stays possible.

**Two settings**, for each person:

- *Commit messages:* written by the agent (with a model profile), or empty.
- *Main branch* of a workspace, when the detected one is wrong.

Everything else follows from the repository. A further setting is added only when users show that reading the repository is not enough.

**Not in the product:** branch naming rules, required message formats, automatic merging or pushing after a turn. Teams have hooks and commands for these.

## How it works

**Setup reader.** One function returns the steps of the current branch and their state. The screens only draw that list, so a new host or step does not touch them.

**Hosts.** A small adapter with five functions: find the request of a branch, open one, read its state, merge, give its address. GitHub through `gh` first, GitLab through `glab` second. Both hold the sign-in, so pbi-agent stores no token. Any other server works up to *Push*.

**Running several steps.** A list on the server that goes on until its target or the first problem. It survives a reload and can be stopped. Merging always asks first.

**Restore points.** Before each git action and around each agent turn, the workspace is saved as a hidden commit through a temporary index. This gives undo, and tells which message changed which file, also for changes made through the shell. Ignored files are left out, large new files too. In a repository where this takes longer than a second, it is limited to git actions, and *Split by task* is not offered.

**Safety.** No force-push, and no change to commits that are on a server. One git action at a time. Switching waits while the agent works. New routes that write check where the request comes from, as the terminal does today. In a workspace that is a subfolder, only its own files are committed, and others are mentioned.

### Tested so far

- In throwaway repositories: reading the main branch when it is called `develop`, a repository without commits, a detached head; a rejected push to a protected branch; the request link that a server prints.
- Committing chosen files while others stay staged, hooks included; restoring an untracked file; finding conflicts without touching files.
- On public GitHub projects: allowed merge methods, own permission, "review required" and "blocked".
- A restore point on a clone with 3,157 files: 31 ms.

Not tested: `glab`, forks with two remotes, very large repositories, Windows.

## Building it

Each step is useful alone and works for more people than the next one.

1. **Commit and undo.** Every repository, no server needed. *Built. Restore points exist around git actions only, so **Split by task** waits for those around agent turns.*
2. **Branches, push, get new commits.** Every remote. *Built. Two buttons, **Commit** and **Commit and push**, stand in for the row of steps. The main branch is detected, not configurable yet.*
3. **Requests on GitHub, and project commands in the dock.** *Built. The dock offers one next step at a time, so there is no row of steps and no run of several steps. Requests are read once a minute while the Changes view is open.*
4. **GitLab, conflicts page.**
5. Later, if asked for: who wrote a line.

**A worktree for each session** came in between, because users asked for it. It is chosen before the first message, with a default in the settings. Everything of that session happens there. The worktree starts without a branch, from any branch, and the first commit names it: Codex and opencode start without one too, and names made from the first message were poor. Bringing the work back is a pull request, or adding the commits to the branch of the project folder.

Beyond git, two things still send people to an IDE: editing a file by hand and searching inside files. They are separate, and small enough to go in between.
