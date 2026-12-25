import type { QueuedFollowUp } from "../../types";
import { Button } from "../ui/button";
import type { ComposerProps } from "./Composer";
import type { ComposerEditor } from "./useComposerEditor";

function queueLabel(item: QueuedFollowUp) {
  if (item.failed) return "Queued follow-up failed";
  if (item.kind === "background_result") {
    return item.auto_wake === false
      ? `Background result ${item.task_id ?? ""} is ready. Send it to continue.`
      : `Background result ${item.task_id ?? ""} will wake the session.`;
  }
  return item.delivery === "checkpoint"
    ? "Follow-up sends after next checkpoint"
    : "Follow-up sends after assistant finishes";
}

export function ComposerQueue({ session, editor }: {
  session: ComposerProps;
  editor: ComposerEditor;
}) {
  const {
    liveSessionId, sessionEnded, isSubmitting, inputEnabled, canQueueFollowUp,
    queuedFollowUps, queuedFollowUp, onCancelQueuedFollowUp, onSendQueuedFollowUp,
    isSendingQueuedFollowUp = false,
  } = session;
  const { setInput, setCursorIndex, setAttachmentMessage, textareaRef, autoResize } = editor;
  const { promptEnhancementPending } = editor.composerActions;
  const displayedQueuedFollowUps = queuedFollowUps ?? (queuedFollowUp ? [queuedFollowUp] : []);
  const canSendQueuedFollowUpNow = (item: QueuedFollowUp) =>
    Boolean(liveSessionId)
    && !sessionEnded
    && !isSubmitting
    && inputEnabled
    && Boolean(onSendQueuedFollowUp)
    && (item.delivery === "after_finish" || item.kind === "background_result");
  if (!displayedQueuedFollowUps.length) return null;

  return (
    <div
      data-follow-up-dock=""
      className="mb-2 flex max-h-60 flex-col overflow-y-auto gap-3 rounded-lg border bg-card p-3"
      aria-label={displayedQueuedFollowUps.length === 1 ? "Queued follow-up" : "Queued follow-ups"}
    >
      {displayedQueuedFollowUps.map((item) => {
        const imageCount = item.image_count ?? 0;
        const canRestoreItemDraft =
          Boolean(item)
          && !sessionEnded
          && !isSubmitting
          && (inputEnabled || canQueueFollowUp)
          && Boolean(onCancelQueuedFollowUp)
          && !promptEnhancementPending
          && item.kind !== "background_result";
        return (
          <div key={item.id} className="flex w-full flex-wrap items-center justify-between gap-3">
            <div className="flex min-w-0 flex-col gap-0.5">
              <span className="text-xs font-medium text-muted-foreground">
                {queueLabel(item)}
              </span>
              <span className="max-w-prose truncate text-xs text-muted-foreground">
                {item.kind === "background_result"
                  ? (item.text.split("\n").find((line) => line.startsWith("command: ")) ?? "")
                  : item.text}
                {imageCount > 0
                  ? ` (${imageCount} image${imageCount === 1 ? "" : "s"})`
                  : ""}
              </span>
              {item.error ? (
                <span className="text-xs text-destructive">
                  {item.error}
                </span>
              ) : null}
            </div>
            <div
              data-follow-up-actions=""
              className="flex shrink-0 flex-wrap items-center justify-end gap-2"
            >
              <Button
                type="button"
                variant="ghost"
                size="sm"
                disabled={isSendingQueuedFollowUp || !canRestoreItemDraft}
                onClick={() => {
                  void (async () => {
                    if (!canRestoreItemDraft) return;
                    await onCancelQueuedFollowUp?.(item.id);
                    setInput(item.text);
                    setCursorIndex(item.text.length);
                    if (imageCount > 0) {
                      setAttachmentMessage("Queued image attachments were removed; attach them again before sending.");
                    }
                    window.requestAnimationFrame(() => {
                      textareaRef.current?.focus();
                      autoResize();
                    });
                  })();
                }}
              >
                Edit
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                disabled={isSendingQueuedFollowUp || !onCancelQueuedFollowUp}
                onClick={() => {
                  void onCancelQueuedFollowUp?.(item.id);
                }}
              >
                Cancel
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={isSendingQueuedFollowUp || !canSendQueuedFollowUpNow(item)}
                onClick={() => {
                  void onSendQueuedFollowUp?.(item.id);
                }}
              >
                {isSendingQueuedFollowUp ? "Sending…" : "Send now"}
              </Button>
            </div>
          </div>
        );
      })}
    </div>
  );
}
