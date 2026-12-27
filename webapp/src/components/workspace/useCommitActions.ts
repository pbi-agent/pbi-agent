import { countLabel } from "@/i18n/format";
import { msg } from "@/i18n";
import { useEffect, useState } from "react";
import { bringIntoProject, commitFiles, discardFiles, getCommits, pushCommits, takeBackCommit, undoGitAction } from "../../api";
import type { GitActionResult, GitError, GitHistory, WorkspaceFileChange } from "../../types";
import { splitPath } from "./fileTree";
import type { CommitDraft } from "./useCommitDraft";
import type { useGitWork } from "./useGitWork";

const NOTICE_MS = 6_000;

const UNDONE = { get commit() { return msg("workspace.commitUndone"); }, get take_back() { return msg("workspace.commitIsBack"); }, get discard() { return msg("workspace.changesAreBack"); }, get update() { return msg("workspace.newCommitsAreGoneAgain"); } } as const;

function describe(files: WorkspaceFileChange[]): string {
  return files.length === 1 ? splitPath(files[0].path).name : countLabel(files.length, "file");
}

/** Where to see what an action did, for as long as nothing else happens. */
export type ResultPage = { link: string; kind: "request" } | { link: string; kind: "push"; count: number };

function pushedPage({ page, count }: GitActionResult): ResultPage | null {
  if (!page) return null;
  return { link: page, kind: "push", count: count ?? 0 };
}

/** Says what just happened, for a moment. */
function useNotice() {
  const [notice, setNotice] = useState<string | null>(null);
  useEffect(() => {
    if (notice === null) return;
    const timer = window.setTimeout(() => setNotice(null), NOTICE_MS);
    return () => window.clearTimeout(timer);
  }, [notice]);
  return [notice, setNotice] as const;
}

export type CommitProblem = GitError & {
  /** Another message is on its way, because a hook refused the first one. */
  retrying?: boolean;
  /** The commits were on their way to this branch of the project folder. */
  into?: string;
};

/** Everything the commit box does to the repository. */
export function useCommitActions({ folder, history, run, running }: ReturnType<typeof useGitWork>, draft: CommitDraft, paused: boolean) {
  const [notice, setNotice] = useNotice();
  const [found, setFound] = useState<{ problem: CommitProblem; branch: string | null } | null>(null);
  /** What is happening, for actions that wait for a server. */
  const [doing, setDoing] = useState<string | null>(null);
  const [page, setPage] = useState<{ branch: string | null; result: ResultPage | null; offer: string | null } | null>(null);
  const undoable: GitHistory["undo"] = history?.undo ?? null;
  const sync = history?.sync;
  const branch = sync?.branch ?? null;
  // On another branch, it is not a problem any more.
  const problem = found?.branch === branch ? found.problem : null;
  const setProblem = (next: CommitProblem | null, on = branch) => setFound(next && { problem: next, branch: on });

  async function act(action: () => Promise<GitActionResult>, done: (result: GitActionResult) => void, during: string | null = null, on = branch) {
    if (running) return;
    setProblem(null);
    setPage(null);
    setDoing(during);
    const result = await run(action);
    setDoing(null);
    if (result.error) setProblem(result.error, on);
    else done(result);
  }

  /** A commit may have started another branch just before. */
  function push(on = branch) {
    return act(() => pushCommits(folder), (result) => {
      setNotice(msg("workspace.pushed"));
      setPage({ branch: on, result: pushedPage(result), offer: result.link ?? null });
    }, msg("workspace.pushingTo", { value0: sync?.remote ?? msg("workspace.theServer") }), on);
  }

  async function commit(andPush = false) {
    const { chosen, message, typed, canWrite } = draft;
    const started = draft.branch;
    if (running || !chosen.length || !message.trim()) return;
    setProblem(null);
    setPage(null);
    const { error } = await run(() => commitFiles(folder, {
      paths: chosen.map((file) => file.path), message, ...(started ? { branch: started } : {}),
    }));
    if (!error) {
      draft.reset();
      draft.setOpen(false);
      setNotice(msg("workspace.committed", { value0: describe(chosen), value1: started ? ` ${msg("workspace.to", { value0: started })}` : "" }));
      if (andPush) await push(started || branch);
      return;
    }
    // One more try by itself; the user reads the new message before it is used.
    const retrying = error.hook === "commit-msg" && !typed && canWrite && !problem?.retrying;
    setProblem({ ...error, retrying });
    if (retrying) draft.rewrite(`${message}\n\n${error.output}`);
  }

  return {
    act,
    /** Tells what happened, and where to see it. */
    say: (text: string, result: ResultPage | null = null) => {
      setNotice(text);
      setPage(result && { branch, result, offer: null });
    },
    notice,
    problem,
    dismissProblem: () => setProblem(null),
    running,
    doing,
    undoable,
    commit,
    push: () => push(),
    /** Where to see the result of the last action, and what the server offers next. */
    page: page && page.branch === branch && !sync?.ahead ? page : null,
    getCommits: (source: "server" | "main") => act(() => getCommits(folder, source), ({ count }) => {
      setNotice(count ? msg("workspace.got", { value0: countLabel(count, "newCommit") }) : msg("workspace.noNewCommits"));
    }, msg("workspace.askingForNewCommits")),
    /** For a session in a worktree: adds its commits to what is open in the project folder. */
    bringIn: async () => {
      const into = sync?.project_branch;
      if (running || !into) return;
      setProblem(null);
      const { error, count } = await run(() => bringIntoProject(folder, into));
      if (error) setProblem({ ...error, into });
      else setNotice(msg("workspace.addedTo", { value0: countLabel(count ?? 0, "commit"), value1: into }));
    },
    undo: () => {
      if (!undoable) return;
      return act(() => undoGitAction(folder), ({ message }) => {
        // The message and the branch of an undone commit wait for the next one.
        if (undoable.kind === "commit") draft.reset(message || null, undoable.branch);
        setNotice(UNDONE[undoable.kind]);
      });
    },
    discard: (files: WorkspaceFileChange[]) => {
      if (paused || !files.length) return;
      return act(() => discardFiles(folder, files.map((file) => file.path)), () => setNotice(msg("workspace.discarded", { value0: describe(files) })));
    },
    takeBack: () => act(() => takeBackCommit(folder), ({ message }) => {
      draft.reset(message || null);
      setNotice(msg("workspace.tookBackTheLastCommit"));
    }),
  };
}

export type CommitActions = ReturnType<typeof useCommitActions>;
