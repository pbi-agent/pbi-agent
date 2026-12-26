import { useQuery } from "@tanstack/react-query";
import { useId, useState } from "react";
import { fetchSessionWorktree } from "../../api";
import type { SessionRecord } from "../../types";
import { Checkbox } from "../ui/checkbox";
import { ConfirmDialog } from "../ui/confirm-dialog";
import { plural } from "../workspace/labels";

/** Tells what happens to the worktree. Files that are in no commit are kept unless the user says otherwise. */
function WorktreeNote({ session, discard, onDiscard }: { session: SessionRecord; discard: boolean; onDiscard: (discard: boolean) => void }) {
  const id = useId();
  const { data: worktree, isPending, error } = useQuery({
    queryKey: ["session-worktree", session.session_id],
    queryFn: () => fetchSessionWorktree(session.session_id, "global"),
    staleTime: 0,
    gcTime: 0,
  });
  if (isPending) return <p className="mt-2">Looking at its worktree…</p>;
  if (error) return <p className="mt-2">Its worktree stays if it has files that are not committed.</p>;
  if (!worktree) return <p className="mt-2">Other sessions use its worktree, so that stays.</p>;
  if (!worktree.exists) return null;
  if (worktree.loose_commits) return <p className="mt-2">Its worktree has {plural(worktree.loose_commits, "commit")} on no branch, so it stays.</p>;
  if (!worktree.changed_files) return <p className="mt-2">Its worktree is deleted too. No commit is lost.</p>;
  const files = plural(worktree.changed_files, "changed file");
  return (
    <>
      <p className="mt-2">Its worktree has {files} that {worktree.changed_files === 1 ? "is" : "are"} not committed, so it stays.</p>
      <div className="mt-2 flex items-center gap-2 text-foreground">
        <Checkbox id={id} checked={discard} onCheckedChange={(checked) => onDiscard(checked === true)} />
        <label htmlFor={id}>Delete the worktree and {files}</label>
      </div>
    </>
  );
}

export function DeleteSessionModal({
  session,
  isDeleting,
  error,
  onConfirm,
  onClose,
}: {
  session: SessionRecord;
  isDeleting: boolean;
  error: string | null;
  onConfirm: (discardFiles: boolean) => void;
  onClose: () => void;
}) {
  const title = session.title || "Untitled session";
  const [discard, setDiscard] = useState(false);

  return (
    <ConfirmDialog
      open
      onOpenChange={(open) => {
        if (!open && !isDeleting) onClose();
      }}
      title="Delete session?"
      description={
        <>
          This will permanently delete <strong>{title}</strong> and all of its
          saved messages.
          {session.worktree_path ? <WorktreeNote session={session} discard={discard} onDiscard={setDiscard} /> : null}
        </>
      }
      confirmLabel="Delete session"
      pendingLabel="Deleting..."
      onConfirm={() => onConfirm(discard)}
      isPending={isDeleting}
      error={error}
    />
  );
}
