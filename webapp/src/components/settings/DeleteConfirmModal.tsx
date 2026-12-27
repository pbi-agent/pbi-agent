import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import { useState, type ReactNode } from "react";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";

interface Props {
  title: string;
  body: ReactNode;
  confirmLabel?: string;
  onConfirm: () => Promise<void>;
  onClose: () => void;
}

export function DeleteConfirmModal({
  title,
  body,
  confirmLabel = msg("common.delete"),
  onConfirm,
  onClose,
}: Props) {
  const { t: msg } = useTranslation("ui");
  const [isPending, setIsPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleConfirm() {
    setIsPending(true);
    setError(null);
    try {
      await onConfirm();
    } catch (err) {
      setError((err as Error).message);
      setIsPending(false);
    }
  }

  return (
    <ConfirmDialog
      open
      onOpenChange={(open) => {
        if (!open && !isPending) onClose();
      }}
      title={title}
      description={body}
      confirmLabel={confirmLabel}
      pendingLabel={msg("settings.deleting")}
      onConfirm={handleConfirm}
      isPending={isPending}
      error={error}
    />
  );
}
