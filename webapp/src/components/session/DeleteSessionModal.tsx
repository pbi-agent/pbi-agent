import { useTranslation } from "react-i18next";
import { countLabel } from "@/i18n/format";
import { useQuery } from "@tanstack/react-query";
import { useId, useState } from "react";
import { fetchSessionWorktree } from "../../api";
import type { SessionRecord } from "../../types";
import { Checkbox } from "../ui/checkbox";
import { ConfirmDialog } from "../ui/confirm-dialog";

/** Tells what happens to the worktree. Files that are in no commit are kept unless the user says otherwise. */
function WorktreeNote({ session, discard, onDiscard }: { session: SessionRecord; discard: boolean; onDiscard: (discard: boolean) => void }) {
  const { t: msg } = useTranslation("ui");
  const id = useId();
  const { data: worktree, isPending, error } = useQuery({
    queryKey: ["session-worktree", session.session_id],
    queryFn: () => fetchSessionWorktree(session.session_id, "global"),
    staleTime: 0,
    gcTime: 0,
  });
  if (isPending) return <p className="mt-2">{msg("session.lookingAtItsWorktree")}</p>;
  if (error) return <p className="mt-2">{msg("session.itsWorktreeStaysIfItHasFiles")}</p>;
  if (!worktree) return <p className="mt-2">{msg("session.otherSessionsUseItsWorktreeSoThat")}</p>;
  if (!worktree.exists) return null;
  if (worktree.loose_commits) return <p className="mt-2">{msg("session.itsWorktreeHas")} {countLabel(worktree.loose_commits, "commit")} {msg("session.onNoBranchSoItStays")}</p>;
  if (!worktree.changed_files) return <p className="mt-2">{msg("session.itsWorktreeIsDeletedTooNoCommit")}</p>;
  const files = countLabel(worktree.changed_files, "changedFile");
  return (
    <>
      <p className="mt-2">{msg("session.itsWorktreeHas")} {files} {countLabel(worktree.changed_files, "notCommitted")}</p>
      <div className="mt-2 flex items-center gap-2 text-foreground">
        <Checkbox id={id} checked={discard} onCheckedChange={(checked) => onDiscard(checked === true)} />
        <label htmlFor={id}>{msg("session.deleteTheWorktreeAnd")} {files}</label>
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
  const { t: msg } = useTranslation("ui");
  const title = session.title || msg("session.untitledSession");
  const [discard, setDiscard] = useState(false);

  return (
    <ConfirmDialog
      open
      onOpenChange={(open) => {
        if (!open && !isDeleting) onClose();
      }}
      title={msg("session.deleteSession")}
      description={
        <>
          {msg("session.thisWillPermanentlyDelete")} <strong>{title}</strong> {msg("session.andAllOfItsSavedMessages")}
          {session.worktree_path ? <WorktreeNote session={session} discard={discard} onDiscard={setDiscard} /> : null}
        </>
      }
      confirmLabel={msg("session.deleteSessionAction")}
      pendingLabel={msg("session.deleting")}
      onConfirm={() => onConfirm(discard)}
      isPending={isDeleting}
      error={error}
    />
  );
}
