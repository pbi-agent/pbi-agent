import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { writeCommitMessage } from "../../api";
import type { CommitText, WorkspaceFileChange } from "../../types";
import { branchName, nameFromTitle } from "./branchChoices";
import { splitPath } from "./fileTree";

const MAX_TITLE = 72;

function plainMessage(files: WorkspaceFileChange[], sessionTitle: string | null): string {
  const title = sessionTitle?.replace(/\s+/g, " ").trim();
  if (title) return title.length > MAX_TITLE ? `${title.slice(0, MAX_TITLE - 1).trimEnd()}\u2026` : title;
  return `Update ${files.length === 1 ? splitPath(files[0].path).name : `${files.length.toLocaleString("en-US")} files`}`;
}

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
  const [generated, setGenerated] = useState<CommitText | null>(null);

  const isOut = (file: WorkspaceFileChange) => choices[file.path] ?? Boolean(file.caution);
  const chosen = files.filter((file) => !isOut(file));
  const writer = useMutation({
    mutationFn: (feedback: string) => writeCommitMessage(workspaceKey, {
      paths: chosen.map((file) => file.path), session_id: sessionId, feedback,
    }),
    retry: false,
  });

  const message = typed ?? generated?.text ?? (chosen.length ? plainMessage(chosen, sessionTitle) : "");
  return {
    chosen,
    isOut,
    leaveOut: (file: WorkspaceFileChange, out: boolean) => setChoices((current) => ({ ...current, [file.path]: out })),
    open,
    setOpen,
    message,
    needsBranch,
    /** Name of the branch that this commit starts. Empty for none. */
    branch: needsBranch ? branchName(typedBranch ?? generated?.branch ?? nameFromTitle(message.split("\n", 1)[0])) : "",
    /** The same as it is being typed. Nothing goes back to the suggestion. */
    typedBranch,
    typeBranch: setTypedBranch,
    generated: typed === null && generated !== null,
    type: (value: string) => {
      // Detach from any pending request so a late reply cannot overwrite edits.
      writer.reset();
      setTyped(value);
    },
    writing: writer.isPending,
    writeError: writer.error?.message ?? null,
    canWrite: writes && !paused && chosen.length > 0,
    rewrite: (feedback = "") => writer.mutate(feedback, {
      onSuccess: (result) => {
        setGenerated(result);
        setTyped(null);
      },
    }),
    /** Starts over, with what is known already for the next commit. */
    reset: (message: string | null = null, branch: string | null = null) => {
      setTyped(message);
      setTypedBranch(branch);
      writer.reset();
      setGenerated(null);
    },
  };
}

export type CommitDraft = ReturnType<typeof useCommitDraft>;
