import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { writeCommitMessage } from "../../api";
import type { CommitText, WorkspaceFileChange } from "../../types";
import { branchName, nameFromTitle } from "./branchChoices";
import { splitPath } from "./fileTree";
import { plural } from "./labels";

/** Leaving out several files in a row asks for one message, not for one each. */
const SETTLE_MS = 600;
const MAX_TITLE = 72;

function useSettled(value: string): boolean {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setSettled(value), SETTLE_MS);
    return () => window.clearTimeout(timer);
  }, [value]);
  return settled === value;
}

/** Good enough to commit with, until a better message arrives. */
function plainMessage(files: WorkspaceFileChange[], sessionTitle: string | null): string {
  const title = sessionTitle?.replace(/\s+/g, " ").trim();
  if (title) return title.length > MAX_TITLE ? `${title.slice(0, MAX_TITLE - 1).trimEnd()}\u2026` : title;
  return `Update ${files.length === 1 ? splitPath(files[0].path).name : plural(files.length, "file")}`;
}

type Attempt = {
  /** Counts commits, so a message never stays for the next one. */
  round: number;
  retry: number;
  /** Why git refused the last message. */
  feedback: string;
};

/** The commit being prepared: which files, and its message. */
export function useCommitDraft({ workspaceKey, sessionId, sessionTitle, files, writes, paused, needsBranch }: {
  workspaceKey: string | null;
  sessionId: string | null;
  sessionTitle: string | null;
  files: WorkspaceFileChange[];
  /** Messages are written by a model. */
  writes: boolean;
  /** The agent is still changing files. */
  paused: boolean;
  /** The work is on no branch yet, so its first commit starts one. */
  needsBranch: boolean;
}) {
  const [choices, setChoices] = useState<Record<string, boolean>>({});
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState<string | null>(null);
  const [typedBranch, setTypedBranch] = useState<string | null>(null);
  const [attempt, setAttempt] = useState<Attempt>({ round: 0, retry: 0, feedback: "" });

  const isOut = (file: WorkspaceFileChange) => choices[file.path] ?? Boolean(file.caution);
  const chosen = files.filter((file) => !isOut(file));
  const selection = chosen.map((file) => `${file.path}\n${file.version}`).join("\n");
  const settled = useSettled(selection);
  // Line counts and versions arrive a moment after the names.
  const known = chosen.length > 0 && chosen.every((file) => file.version !== "");
  const { data, isFetching, error } = useQuery({
    queryKey: ["commit-message", workspaceKey, sessionId, attempt.round, attempt.retry, selection],
    queryFn: () => writeCommitMessage(workspaceKey, {
      paths: chosen.map((file) => file.path), session_id: sessionId, feedback: attempt.feedback,
    }),
    enabled: open && writes && !paused && typed === null && known && settled,
    staleTime: Infinity,
    retry: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    placeholderData: (previous: CommitText | undefined, query: { queryKey: readonly unknown[] } | undefined) => (
      query?.queryKey[1] === workspaceKey && query.queryKey[3] === attempt.round ? previous : undefined
    ),
  });

  const message = typed ?? data?.text ?? (chosen.length ? plainMessage(chosen, sessionTitle) : "");
  return {
    chosen,
    isOut,
    leaveOut: (file: WorkspaceFileChange, out: boolean) => setChoices((current) => ({ ...current, [file.path]: out })),
    open,
    setOpen,
    message,
    needsBranch,
    /** Name of the branch that this commit starts. Empty for none. */
    branch: needsBranch ? branchName(typedBranch ?? data?.branch ?? nameFromTitle(message.split("\n", 1)[0])) : "",
    /** The same as it is being typed. Nothing goes back to the suggestion. */
    typedBranch,
    typeBranch: setTypedBranch,
    /** The user wrote this message, so nothing replaces it. */
    typed: typed !== null,
    type: setTyped,
    writing: isFetching && typed === null,
    writeError: error?.message ?? null,
    canWrite: writes && !paused,
    rewrite: (feedback = "") => {
      setTyped(null);
      setAttempt((current) => ({ ...current, retry: current.retry + 1, feedback }));
    },
    /** Starts over, with what is known already for the next commit. */
    reset: (message: string | null = null, branch: string | null = null) => {
      setTyped(message);
      setTypedBranch(branch);
      setAttempt(({ round }) => ({ round: round + 1, retry: 0, feedback: "" }));
    },
  };
}

export type CommitDraft = ReturnType<typeof useCommitDraft>;
