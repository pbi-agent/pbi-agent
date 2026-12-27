import { msg } from "@/i18n";
import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";
import type { ComposerProps } from "./Composer";
import type { ComposerEditor } from "./useComposerEditor";

function submissionAttachments(items: ComposerEditor["images"]["pendingImages"]) {
  const files = items.filter((item) => item.source === "picker").map((item) => item.file);
  const images = items.filter((item) => item.source === "clipboard").map((item) => item.file);
  return files.length ? { files, images } : { images };
}

export type FollowUpTiming = "checkpoint" | "after_finish";

export const FOLLOW_UP_OPTIONS: Array<{
  timing: FollowUpTiming;
  label: string;
  description: string;
  badge: string;
  badgeVariant: "outline" | "secondary";
  badgeKind: string;
}> = [
  {
    timing: "checkpoint",
    get label() { return msg("session.afterNextSafeCheckpoint"); },
    get description() { return msg("session.sendToTheLiveSessionAsSoon"); },
    badge: "soon",
    badgeVariant: "outline",
    badgeKind: "project",
  },
  {
    timing: "after_finish",
    get label() { return msg("session.afterAssistantFinishes"); },
    get description() { return msg("session.queueOnTheBackendAndSendAutomatically"); },
    badge: "later",
    badgeVariant: "secondary",
    badgeKind: "built-in",
  },
];

export function useComposerSubmission(
  editor: ComposerEditor,
  { liveSessionId, onSubmit }: ComposerProps,
  canSend: boolean,
  canDraftFollowUp: boolean,
) {
  const {
    input, setInput, setCursorIndex, textareaRef, resetHistoryBrowsing, setAttachmentMessage,
    hasSnippets, replySnippets, pasteSnippets, setReplySnippets, setPasteSnippets, buildMessageText,
  } = editor;
  const { pendingImages, clearPendingImages } = editor.images;
  const { closeCompletions } = editor.suggestions.completions;
  const { isPromptEnhancementPending } = editor.composerActions;
  const [followUpChoicesOpen, setFollowUpChoicesOpen] = useState(false);
  const [followUpSelectedIndex, setFollowUpSelectedIndex] = useState(0);
  const refocusAfterSubmitRef = useRef(false);
  if (followUpChoicesOpen && !canDraftFollowUp) setFollowUpChoicesOpen(false);

  // A send may leave the input enabled or unlock it later for follow-ups.
  useEffect(() => {
    if (!refocusAfterSubmitRef.current || !editor.composerInputAvailable) return;
    refocusAfterSubmitRef.current = false;
    const textarea = textareaRef.current;
    if (!textarea) return;
    const active = document.activeElement;
    const sendButtonFocused = active instanceof HTMLButtonElement &&
      active.type === "submit" && active.form === textarea.form;
    if (!active || active === document.body || sendButtonFocused) textarea.focus();
  });

  const clearComposerDraft = useCallback(() => {
    refocusAfterSubmitRef.current = true;
    clearPendingImages();
    setReplySnippets([]);
    setPasteSnippets([]);
    resetHistoryBrowsing();
    setInput("");
    setAttachmentMessage(null);
    setCursorIndex(0);
    closeCompletions();
    setFollowUpChoicesOpen(false);
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
    }
  }, [clearPendingImages, closeCompletions, resetHistoryBrowsing, setAttachmentMessage, setCursorIndex,
    setInput, setPasteSnippets, setReplySnippets, textareaRef]);

  const submitValue = useCallback(
    async (textValue: string) => {
      if (isPromptEnhancementPending()) return;
      const trimmed = textValue.trim();
      if (!trimmed && !hasSnippets) return;
      if (trimmed.startsWith("!") && replySnippets.length > 0) {
        setAttachmentMessage(msg("session.shellCommandsCannotIncludeReplySnippets"));
        return;
      }
      if (trimmed.startsWith("!") && pasteSnippets.length > 0) {
        setAttachmentMessage(msg("session.shellCommandsCannotIncludePastedSnippets"));
        return;
      }
      if (trimmed.startsWith("!") && pendingImages.length > 0) {
        setAttachmentMessage(
          msg("session.shellCommandsCannotIncludeAttachments"),
        );
        return;
      }
      if (!canSend) {
        if (canDraftFollowUp) {
          closeCompletions();
          setFollowUpSelectedIndex(0);
          setFollowUpChoicesOpen(true);
          setAttachmentMessage(null);
        }
        return;
      }

      try {
        await onSubmit({
          text: buildMessageText(trimmed),
          ...submissionAttachments(pendingImages),
        });
        clearComposerDraft();
      } catch (error) {
        setAttachmentMessage(
          error instanceof Error ? error.message : msg("session.unableToSendTheMessage"),
        );
      }
    },
    [buildMessageText, canDraftFollowUp, canSend, clearComposerDraft, closeCompletions, hasSnippets, isPromptEnhancementPending, onSubmit, pasteSnippets.length, pendingImages, replySnippets.length, setAttachmentMessage],
  );

  const queueFollowUp = useCallback(
    async (timing: FollowUpTiming) => {
      if (!canDraftFollowUp) {
        setFollowUpChoicesOpen(false);
        return;
      }
      if (!liveSessionId) {
        setFollowUpChoicesOpen(false);
        return;
      }
      const textValue = textareaRef.current?.value ?? input;
      const trimmed = textValue.trim();
      if (!trimmed && !hasSnippets) return;
      if (trimmed.startsWith("!")) {
        setAttachmentMessage(msg("session.shellCommandsCannotBeSentAsFollow"));
        setFollowUpChoicesOpen(false);
        return;
      }
      setFollowUpChoicesOpen(false);
      try {
        await onSubmit({
          text: buildMessageText(trimmed),
          ...submissionAttachments(pendingImages),
          followUpDelivery: timing,
        });
        clearComposerDraft();
      } catch (error) {
        setAttachmentMessage(
          error instanceof Error
            ? error.message
            : msg("session.unableToQueueTheFollowUp"),
        );
      }
    },
    [buildMessageText, canDraftFollowUp, clearComposerDraft, hasSnippets, input, liveSessionId, onSubmit, pendingImages, setAttachmentMessage, textareaRef],
  );

  const activateFollowUpChoice = (timing: FollowUpTiming) => {
    if (!canDraftFollowUp) {
      setFollowUpChoicesOpen(false);
      return;
    }
    void queueFollowUp(timing);
  };

  const handleFollowUpKey = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (!followUpChoicesOpen) return false;
    const arrow = event.key === "ArrowDown" || event.key === "ArrowUp";
    if (arrow && !event.altKey && !event.ctrlKey && !event.metaKey) {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      const count = FOLLOW_UP_OPTIONS.length;
      setFollowUpSelectedIndex((prev) => (prev + step + count) % count);
      return true;
    }
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      activateFollowUpChoice(
        FOLLOW_UP_OPTIONS[followUpSelectedIndex]?.timing ?? FOLLOW_UP_OPTIONS[0].timing,
      );
      return true;
    }
    if (event.key === "Escape") {
      event.preventDefault();
      setFollowUpChoicesOpen(false);
      return true;
    }
    return false;
  };

  return {
    submitValue, followUpChoicesOpen, followUpSelectedIndex, setFollowUpSelectedIndex,
    activateFollowUpChoice, handleFollowUpKey,
  };
}
