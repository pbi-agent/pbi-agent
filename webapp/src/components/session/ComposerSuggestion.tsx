import { useTranslation } from "react-i18next";
import { CornerDownRightIcon, SendHorizontalIcon } from "lucide-react";
import { Button } from "../ui/button";
import type { ComposerProps } from "./Composer";
import type { ComposerEditor } from "./useComposerEditor";

/** The likely next message. It stays a suggestion until the user clicks it. */
export function ComposerSuggestion({ session, editor, canSend }: {
  session: ComposerProps;
  editor: ComposerEditor;
  canSend: boolean;
}) {
  const { t: msg } = useTranslation("ui");
  const { nextPrompt, onSubmit, isProcessing, queuedFollowUps } = session;
  const { input, hasSnippets, dictationState, setAttachmentMessage, textareaRef } = editor;
  const drafting = Boolean(input.trim()) || hasSnippets || editor.images.pendingImages.length > 0;
  if (
    !nextPrompt || !canSend || isProcessing || drafting || queuedFollowUps?.length
    || dictationState !== "idle" || editor.composerActions.promptEnhancementPending
  ) return null;

  const send = async () => {
    // The button goes away, so the keyboard stays with the message box.
    textareaRef.current?.focus();
    setAttachmentMessage(null);
    try {
      await onSubmit({ text: nextPrompt, images: [] });
    } catch (error) {
      setAttachmentMessage(error instanceof Error ? error.message : msg("session.unableToSendTheMessage"));
    }
  };

  return (
    <div className="animate-in pb-1 fade-in slide-in-from-bottom-1 motion-reduce:animate-none">
      <Button
        type="button"
        variant="ghost"
        size="sm"
        className="h-auto w-full justify-start text-left whitespace-normal"
        aria-label={msg("session.sendSuggestedMessage", { value0: nextPrompt })}
        onClick={() => void send()}
      >
        {/* Lines up with the prompt below. */}
        <CornerDownRightIcon aria-hidden="true" className="mr-2 -ml-1 text-primary" />
        <span className="min-w-0 flex-1 py-1 wrap-anywhere text-muted-foreground group-hover/button:text-foreground">{nextPrompt}</span>
        <SendHorizontalIcon aria-hidden="true" className="text-muted-foreground group-hover/button:text-foreground" />
      </Button>
    </div>
  );
}
