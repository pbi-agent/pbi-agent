import { PlusIcon } from "lucide-react";
import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useMemo,
  useRef,
  useState,
  type ClipboardEvent,
  type KeyboardEvent,
  type SyntheticEvent,
} from "react";
import { searchSlashCommands } from "../../api";
import { type CompletionItem } from "../../hooks/useComposerCompletions";
import { useSkillNamesByPath } from "../../hooks/useSkillCatalog";
import { getComposerDraft, setComposerDraft } from "../../lib/composerDraft";
import {
  getPasteSnippetLimit,
  serializePasteMessage,
  shouldConvertPaste,
  type PasteSnippet,
} from "../../lib/pasteSnippets";
import { serializeReplyMessage, type ReplySnippet } from "../../lib/replySnippets";
import { cn } from "../../lib/utils";
import type { QueuedFollowUp } from "../../types";
import { Attachment, AttachmentRemove } from "../ui/attachment";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { InputGroup, InputGroupAddon, InputGroupButton, InputGroupTextarea } from "../ui/input-group";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";
import { ComposerActionButtons, useComposerActions } from "./ComposerActions";
import { COMPLETIONS_PANEL_CLASS, ComposerCompletionList } from "./ComposerCompletionList";
import {
  buildAgentReplacement,
  buildMentionReplacement,
  buildSkillReplacement,
  buildSlashReplacement,
} from "./composerReplacements";
import { DictationTimeline } from "./DictationTimeline";
import { ImageLightbox } from "./ImageLightbox";
import { PasteSnippetCard } from "./PasteSnippetCard";
import { HIGHLIGHT_COLORS } from "./promptHighlights";
import { ReplySnippetCard } from "./ReplySnippetCard";
import { useComposerDictation } from "./useComposerDictation";
import { useComposerImages } from "./useComposerImages";
import { useComposerSuggestions } from "./useComposerSuggestions";

export interface ComposerHandle {
  suggest: (text: string) => void;
  focus: () => void;
  addReplySnippet: (quote: string, comment: string) => void;
}

interface ComposerProps {
  inputEnabled: boolean;
  sessionEnded: boolean;
  liveSessionId: string | null;
  branchIndicator?: React.ReactNode;
  workspaceKey?: string | null;
  workspaceFileIndexGeneration?: string | null;
  workspaceFileIndexRevision?: number | null;
  /** Chronological oldest-to-newest user input text for the current conversation. */
  inputHistory?: string[];
  canCreateSession?: boolean;
  supportsImageInputs: boolean;
  interactiveMode: boolean;
  isSubmitting: boolean;
  isProcessing?: boolean;
  canQueueFollowUp?: boolean;
  queuedFollowUps?: QueuedFollowUp[];
  queuedFollowUp?: QueuedFollowUp | null;
  onSubmit: (payload: { text: string; images: File[]; followUpDelivery?: FollowUpTiming }) => Promise<void>;
  onSendQueuedFollowUp?: (id: string) => Promise<void> | void;
  onCancelQueuedFollowUp?: (id: string) => Promise<void> | void;
  isSendingQueuedFollowUp?: boolean;
  canInterrupt?: boolean;
  isInterrupting?: boolean;
  dictationAvailable?: boolean;
  dictationUnavailableReason?: string | null;
  onTranscribeDictation?: (file: File) => Promise<string>;
  onEnhancePrompt?: (text: string) => Promise<string>;
  restoredInput?: string | null;
  onRestoredInputConsumed?: () => void;
  onInterrupt?: () => void;
}

type ComposerInputStateBorder = "shell" | "interactive" | "processing" | "recording";

const INPUT_STATE_BORDER_CLASS: Record<ComposerInputStateBorder, string> = {
  shell: "*:data-[slot=input-group]:border-chart-4",
  interactive: "*:data-[slot=input-group]:border-primary",
  processing: "*:data-[slot=input-group]:border-primary/70",
  recording: "*:data-[slot=input-group]:border-destructive/50",
};

type FollowUpTiming = "checkpoint" | "after_finish";

const FOLLOW_UP_OPTIONS: Array<{
  timing: FollowUpTiming;
  label: string;
  description: string;
  badge: string;
  badgeVariant: "outline" | "secondary";
  badgeKind: string;
}> = [
  {
    timing: "checkpoint",
    label: "After next safe checkpoint",
    description: "Send to the live session as soon as pbi-agent can accept queued input.",
    badge: "soon",
    badgeVariant: "outline",
    badgeKind: "project",
  },
  {
    timing: "after_finish",
    label: "After assistant finishes",
    description: "Queue on the backend and send automatically when the current turn is ready.",
    badge: "later",
    badgeVariant: "secondary",
    badgeKind: "built-in",
  },
];

type ImageFileInput = HTMLInputElement & {
  showPicker?: () => void;
};

const SLASH_COMMAND_COMPLETION_LIMIT = 200;
const PLAIN_PASTE_WINDOW_MS = 1000;
const DRAFT_CONFLICT = "Clear the current draft before starting another command.";

export const Composer = forwardRef<ComposerHandle, ComposerProps>(function Composer({
  inputEnabled,
  sessionEnded,
  liveSessionId,
  branchIndicator,
  workspaceKey = null,
  workspaceFileIndexGeneration = null,
  workspaceFileIndexRevision = null,
  inputHistory = [],
  canCreateSession = false,
  supportsImageInputs,
  interactiveMode,
  isSubmitting,
  isProcessing = false,
  canQueueFollowUp = false,
  queuedFollowUps,
  queuedFollowUp = null,
  onSubmit,
  onSendQueuedFollowUp,
  onCancelQueuedFollowUp,
  isSendingQueuedFollowUp = false,
  canInterrupt = false,
  isInterrupting = false,
  dictationAvailable = false,
  dictationUnavailableReason = "Choose a speech-to-text provider in Settings to use dictation.",
  onTranscribeDictation,
  onEnhancePrompt,
  restoredInput = null,
  onRestoredInputConsumed,
  onInterrupt,
}, ref) {
  const showStopButton = canInterrupt;
  const [input, setInput] = useState(getComposerDraft);
  const [replySnippets, setReplySnippets] = useState<ReplySnippet[]>([]);
  const [pasteSnippets, setPasteSnippets] = useState<PasteSnippet[]>([]);
  const hasSnippets = replySnippets.length + pasteSnippets.length > 0;
  const buildMessageText = useCallback(
    (trimmed: string) =>
      serializePasteMessage(pasteSnippets, serializeReplyMessage(replySnippets, trimmed)),
    [pasteSnippets, replySnippets],
  );
  const [attachmentMessage, setAttachmentMessage] = useState<string | null>(null);
  const [cursorIndex, setCursorIndex] = useState(() => getComposerDraft().length);
  const [historyIndex, setHistoryIndex] = useState<number | null>(null);
  const [historyDraft, setHistoryDraft] = useState<string | null>(null);
  const [followUpChoicesOpen, setFollowUpChoicesOpen] = useState(false);
  const [followUpSelectedIndex, setFollowUpSelectedIndex] = useState(0);
  const refocusAfterSubmitRef = useRef(false);
  const plainPasteRequestedAtRef = useRef<number | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const highlightRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<ImageFileInput>(null);

  const {
    pendingImages, previewIndex, setPreviewIndex, appendFiles, clearPendingImages, removePendingImage,
  } = useComposerImages(supportsImageInputs, textareaRef, setAttachmentMessage);

  const autoResize = useCallback(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, []);

  const canSend =
    (Boolean(liveSessionId) || canCreateSession) && inputEnabled && !sessionEnded && !isSubmitting;
  const displayedQueuedFollowUps = queuedFollowUps ?? (queuedFollowUp ? [queuedFollowUp] : []);
  const canSendQueuedFollowUpNow = (item: QueuedFollowUp) =>
    Boolean(liveSessionId)
    && !sessionEnded
    && !isSubmitting
    && inputEnabled
    && Boolean(onSendQueuedFollowUp)
    && (item.delivery === "after_finish" || item.kind === "background_result");
  const canDraftFollowUp =
    Boolean(liveSessionId)
    && canQueueFollowUp
    && !inputEnabled
    && !sessionEnded
    && !isSubmitting;
  if (followUpChoicesOpen && !canDraftFollowUp) setFollowUpChoicesOpen(false);

  const skillNamesByPath = useSkillNamesByPath();
  const { completions, isShellMode, activeSlashCommand, shellCommandPreview, highlightSegments } =
    useComposerSuggestions({
      input, cursorIndex, enabled: canSend || canDraftFollowUp,
      workspaceKey, workspaceFileIndexGeneration, workspaceFileIndexRevision,
    });
  const {
    completionMode, completionItems, completionOpen, completionSelectedIndex,
    setCompletionSelectedIndex, closeCompletions,
  } = completions;

  const resetHistoryBrowsing = useCallback(() => {
    setHistoryIndex(null);
    setHistoryDraft(null);
  }, []);

  const syncCursor = useCallback(() => {
    setCursorIndex(textareaRef.current?.selectionStart ?? 0);
  }, []);

  const syncHighlightScroll = useCallback(() => {
    if (!textareaRef.current || !highlightRef.current) return;
    highlightRef.current.scrollTop = textareaRef.current.scrollTop;
    highlightRef.current.scrollLeft = textareaRef.current.scrollLeft;
  }, []);

  useEffect(() => {
    syncHighlightScroll();
  }, [input, syncHighlightScroll]);

  useEffect(() => {
    setComposerDraft(input);
  }, [input]);

  const applyInputState = useCallback(
    (nextInput: string, nextCursor: number) => {
      setInput(nextInput);
      setCursorIndex(nextCursor);
      closeCompletions();

      window.requestAnimationFrame(() => {
        const nextElement = textareaRef.current;
        if (!nextElement) return;
        nextElement.focus();
        nextElement.selectionStart = nextCursor;
        nextElement.selectionEnd = nextCursor;
        autoResize();
      });
    },
    [autoResize, closeCompletions],
  );

  const insertDictationTranscript = useCallback(
    (transcript: string) => {
      const trimmedTranscript = transcript.trim();
      if (!trimmedTranscript) {
        setAttachmentMessage("No speech was detected.");
        return;
      }

      const currentInput = textareaRef.current?.value ?? input;
      const separator =
        currentInput.trim().length === 0 || /\s$/.test(currentInput) ? "" : " ";
      const nextInput = `${currentInput}${separator}${trimmedTranscript}`;
      resetHistoryBrowsing();
      setAttachmentMessage(null);
      applyInputState(nextInput, nextInput.length);
    },
    [applyInputState, input, resetHistoryBrowsing],
  );

  const { dictationState, toggleDictation, getDictationFrequencyData } = useComposerDictation({
    dictationAvailable, dictationUnavailableReason, onTranscribeDictation,
    insertDictationTranscript, setAttachmentMessage,
  });

  // Reflow restored drafts and wrapped lines when the chat pane changes width.
  const recording = dictationState === "recording";
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    autoResize();
    let width = el.clientWidth;
    const observer = new ResizeObserver(() => {
      if (width === el.clientWidth) return;
      width = el.clientWidth;
      autoResize();
      syncHighlightScroll();
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, [autoResize, recording, syncHighlightScroll]);

  useImperativeHandle(ref, () => ({
    suggest: (text: string) => {
      const el = textareaRef.current;
      if (!el || el.disabled || dictationState !== "idle") return;
      // Never reinterpret an existing draft as a command or append to a shell command.
      const startsCommand = text === "!" || text === "/";
      if ((input.trim() && startsCommand) || isShellMode) {
        setAttachmentMessage(DRAFT_CONFLICT);
        el.focus();
        return;
      }
      const prefix = input && !/\s$/.test(input) ? `${input} ` : input;
      const next = startsCommand ? text : prefix + text;
      resetHistoryBrowsing();
      setAttachmentMessage(null);
      applyInputState(next, next.length);
    },
    focus: () => textareaRef.current?.focus(),
    addReplySnippet: (quote: string, comment: string) => {
      setReplySnippets((current) => [
        ...current,
        { id: `reply-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`, quote, comment },
      ]);
      textareaRef.current?.focus();
    },
  }));

  const applyHistoryInput = useCallback(
    (nextInput: string, shouldExitHistory = false) => {
      setInput(nextInput);
      setCursorIndex(nextInput.length);
      if (shouldExitHistory) {
        resetHistoryBrowsing();
      }
      closeCompletions();

      window.requestAnimationFrame(() => {
        const nextElement = textareaRef.current;
        if (!nextElement) return;
        nextElement.focus();
        nextElement.selectionStart = nextInput.length;
        nextElement.selectionEnd = nextInput.length;
        autoResize();
      });
    },
    [autoResize, closeCompletions, resetHistoryBrowsing],
  );

  const applyEnhancedPrompt = useCallback(
    (enhancedText: string) => {
      resetHistoryBrowsing();
      applyInputState(enhancedText, enhancedText.length);
    },
    [applyInputState, resetHistoryBrowsing],
  );
  const getCurrentInput = useCallback(
    () => textareaRef.current?.value ?? input,
    [input],
  );

  const composerActions = useComposerActions({
    input,
    hasSnippets,
    canSend: canSend || canDraftFollowUp,
    isProcessing,
    showStopButton,
    isShellMode,
    dictationState,
    dictationAvailable,
    hasDictationHandler: Boolean(onTranscribeDictation),
    onEnhancePrompt,
    getCurrentInput,
    applyEnhancedPrompt,
    toggleDictation,
  });
  const isPromptEnhancementPending = composerActions.isPromptEnhancementPending;
  const promptEnhancementPending = composerActions.promptEnhancementPending;
  const composerInputAvailable = (canSend || canDraftFollowUp) && !promptEnhancementPending;
  useEffect(() => {
    if (!composerInputAvailable) {
      closeCompletions();
    }
  }, [closeCompletions, composerInputAvailable]);
  const showFollowUpSubmitButton =
    canDraftFollowUp && (input.trim().length > 0 || hasSnippets);
  const showActionStopButton = showStopButton && !showFollowUpSubmitButton;
  const showFollowUpReadyAnimation =
    isProcessing
    && canDraftFollowUp
    && !isShellMode
    && dictationState !== "recording"
    && !promptEnhancementPending;
  const showProcessingAnimation =
    (isProcessing && !sessionEnded && !canSend && !canDraftFollowUp) || promptEnhancementPending;
  // One state border at a time, in the precedence the generated CSS gave the
  // overlapping classes (processing > interactive > recording > shell). The
  // hover border is gated on the same value: it has the same specificity as a
  // state border and must not override it.
  const inputStateBorder: ComposerInputStateBorder | null = showProcessingAnimation
    ? "processing"
    : interactiveMode
      ? "interactive"
      : dictationState === "recording"
        ? "recording"
        : isShellMode
          ? "shell"
          : null;
  const showHoverBorder = composerInputAvailable && inputStateBorder === null;
  const processingStatusLabel = promptEnhancementPending
    ? "Enhancing prompt"
    : showFollowUpReadyAnimation
      ? "Assistant is working. You can draft a follow-up."
      : "Assistant is processing";
  const imagePickerRestriction = isShellMode
    ? "Images cannot be attached to shell commands"
    : !supportsImageInputs
      ? "The current provider does not support image inputs."
      : null;

  const applyCompletion = useCallback(
    (
      item: CompletionItem,
      currentText?: string,
      currentCursor?: number,
    ): { nextInput: string; nextCursor: number } | null => {
      const textValue = currentText ?? textareaRef.current?.value ?? input;
      const cursorValue =
        currentCursor ?? textareaRef.current?.selectionStart ?? cursorIndex;
      const nextState =
        item.kind === "mention"
          ? buildMentionReplacement(item.mention, skillNamesByPath, textValue, cursorValue)
          : item.kind === "agent"
            ? buildAgentReplacement(item.agent, textValue, cursorValue)
          : item.kind === "skill"
            ? buildSkillReplacement(item.skill, textValue, cursorValue)
            : buildSlashReplacement(item.command, textValue, cursorValue);
      if (!nextState) {
        return null;
      }

      resetHistoryBrowsing();
      applyInputState(nextState.nextInput, nextState.nextCursor);
      return nextState;
    },
    [applyInputState, skillNamesByPath, cursorIndex, input, resetHistoryBrowsing],
  );

  useEffect(() => {
    if (!restoredInput) {
      return undefined;
    }
    const timeoutId = window.setTimeout(() => {
      resetHistoryBrowsing();
      setInput(restoredInput);
      setCursorIndex(restoredInput.length);
      onRestoredInputConsumed?.();
      const element = textareaRef.current;
      if (!element) return;
      element.focus();
      element.selectionStart = restoredInput.length;
      element.selectionEnd = restoredInput.length;
      autoResize();
    }, 0);
    return () => window.clearTimeout(timeoutId);
  }, [autoResize, onRestoredInputConsumed, resetHistoryBrowsing, restoredInput]);

  const inputHistorySignature = useMemo(() => JSON.stringify(inputHistory), [inputHistory]);
  const inputHistorySignatureRef = useRef(inputHistorySignature);

  useEffect(() => {
    if (inputHistorySignatureRef.current === inputHistorySignature) {
      return undefined;
    }

    inputHistorySignatureRef.current = inputHistorySignature;
    if (historyIndex === null && historyDraft === null) {
      return undefined;
    }

    const timeoutId = window.setTimeout(() => {
      if (historyIndex !== null) {
        applyHistoryInput(historyDraft ?? "", true);
        return;
      }
      resetHistoryBrowsing();
    }, 0);
    return () => window.clearTimeout(timeoutId);
  }, [
    applyHistoryInput,
    historyDraft,
    historyIndex,
    inputHistorySignature,
    resetHistoryBrowsing,
  ]);

  useEffect(() => {
    if (!refocusAfterSubmitRef.current || !canSend) {
      return undefined;
    }

    refocusAfterSubmitRef.current = false;
    const animationFrame = window.requestAnimationFrame(() => {
      textareaRef.current?.focus();
    });
    return () => window.cancelAnimationFrame(animationFrame);
  }, [canSend]);

  const clearComposerDraft = useCallback(() => {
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
  }, [clearPendingImages, closeCompletions, resetHistoryBrowsing]);

  const openImagePicker = useCallback(() => {
    if (!composerInputAvailable || imagePickerRestriction) return;
    const inputElement = fileInputRef.current;
    if (!inputElement) {
      return;
    }

    if (typeof inputElement.showPicker === "function") {
      inputElement.showPicker();
      return;
    }

    inputElement.click();
  }, [composerInputAvailable, imagePickerRestriction]);

  const submitValue = useCallback(
    async (textValue: string) => {
      if (isPromptEnhancementPending()) return;
      const trimmed = textValue.trim();
      if (!trimmed && !hasSnippets) return;
      if (trimmed.startsWith("!") && replySnippets.length > 0) {
        setAttachmentMessage("Shell commands cannot include reply snippets.");
        return;
      }
      if (trimmed.startsWith("!") && pasteSnippets.length > 0) {
        setAttachmentMessage("Shell commands cannot include pasted snippets.");
        return;
      }
      if (trimmed.startsWith("!") && pendingImages.length > 0) {
        setAttachmentMessage(
          "Shell commands cannot include image attachments.",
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
        refocusAfterSubmitRef.current = true;
        await onSubmit({
          text: buildMessageText(trimmed),
          images: pendingImages.map((image) => image.file),
        });
        clearComposerDraft();
      } catch (error) {
        refocusAfterSubmitRef.current = false;
        setAttachmentMessage(
          error instanceof Error ? error.message : "Unable to send the message.",
        );
      }
    },
    [buildMessageText, canDraftFollowUp, canSend, clearComposerDraft, closeCompletions, hasSnippets, isPromptEnhancementPending, onSubmit, pasteSnippets.length, pendingImages, replySnippets.length],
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
        setAttachmentMessage("Shell commands cannot be sent as follow-ups while the assistant is processing.");
        setFollowUpChoicesOpen(false);
        return;
      }
      setFollowUpChoicesOpen(false);
      try {
        await onSubmit({
          text: buildMessageText(trimmed),
          images: pendingImages.map((image) => image.file),
          followUpDelivery: timing,
        });
        clearComposerDraft();
      } catch (error) {
        setAttachmentMessage(
          error instanceof Error
            ? error.message
            : "Unable to queue the follow-up.",
        );
      }
    },
    [buildMessageText, canDraftFollowUp, clearComposerDraft, hasSnippets, input, liveSessionId, onSubmit, pendingImages],
  );

  const handleSubmit = async (event?: SyntheticEvent<HTMLFormElement, SubmitEvent>) => {
    event?.preventDefault();
    await submitValue(input);
  };

  const handleSlashEnter = useCallback(async () => {
    const currentText = textareaRef.current?.value ?? input;
    const currentCursor = textareaRef.current?.selectionStart ?? cursorIndex;
    const selectedCompletion =
      completionMode === "slash"
        ? (completionItems[completionSelectedIndex] ?? completionItems[0])
        : undefined;

    if (selectedCompletion?.kind === "slash") {
      const nextState = buildSlashReplacement(
        selectedCompletion.command,
        currentText,
        currentCursor,
      );
      if (nextState) {
        await submitValue(nextState.nextInput);
        return;
      }
    }

    if (activeSlashCommand) {
      try {
        const commands = await searchSlashCommands(
          activeSlashCommand.query,
          SLASH_COMMAND_COMPLETION_LIMIT,
        );
        const firstMatch = commands[0];
        if (firstMatch) {
          const nextState = buildSlashReplacement(
            firstMatch,
            currentText,
            currentCursor,
          );
          if (nextState) {
            await submitValue(nextState.nextInput);
            return;
          }
        }
      } catch {
        // Fall back to submitting the current slash input unchanged.
      }
    }

    await submitValue(currentText);
  }, [
    activeSlashCommand,
    completionItems,
    completionMode,
    completionSelectedIndex,
    cursorIndex,
    input,
    submitValue,
  ]);

  const activateFollowUpChoice = (timing: FollowUpTiming) => {
    if (!canDraftFollowUp) {
      setFollowUpChoicesOpen(false);
      return;
    }
    void queueFollowUp(timing);
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (
      (event.ctrlKey || event.metaKey) &&
      event.shiftKey &&
      (event.key.toLowerCase() === "v" || event.code === "KeyV")
    ) {
      plainPasteRequestedAtRef.current = Date.now();
    }
    if (completionOpen) {
      const hasCompletionItems = completionItems.length > 0;
      if (hasCompletionItems && event.key === "ArrowDown") {
        event.preventDefault();
        setCompletionSelectedIndex((prev) => (prev + 1) % completionItems.length);
        return;
      }
      if (!hasCompletionItems && event.key === "ArrowDown") {
        event.preventDefault();
        return;
      }
      if (hasCompletionItems && event.key === "ArrowUp") {
        event.preventDefault();
        setCompletionSelectedIndex(
          (prev) => (prev - 1 + completionItems.length) % completionItems.length,
        );
        return;
      }
      if (!hasCompletionItems && event.key === "ArrowUp") {
        event.preventDefault();
        return;
      }
      if (hasCompletionItems && event.key === "Tab") {
        event.preventDefault();
        void applyCompletion(
          completionItems[completionSelectedIndex] ?? completionItems[0],
        );
        return;
      }
      if (event.key === "Enter" && !event.shiftKey && completionMode === "slash") {
        event.preventDefault();
        void handleSlashEnter();
        return;
      }
      if (hasCompletionItems && event.key === "Enter") {
        event.preventDefault();
        void applyCompletion(
          completionItems[completionSelectedIndex] ?? completionItems[0],
        );
        return;
      }
      if (event.key === "Escape") {
        event.preventDefault();
        closeCompletions();
        return;
      }
    }

    if (followUpChoicesOpen) {
      if (event.key === "ArrowDown" && !event.altKey && !event.ctrlKey && !event.metaKey) {
        event.preventDefault();
        setFollowUpSelectedIndex((prev) => (prev + 1) % FOLLOW_UP_OPTIONS.length);
        return;
      }
      if (event.key === "ArrowUp" && !event.altKey && !event.ctrlKey && !event.metaKey) {
        event.preventDefault();
        setFollowUpSelectedIndex(
          (prev) => (prev - 1 + FOLLOW_UP_OPTIONS.length) % FOLLOW_UP_OPTIONS.length,
        );
        return;
      }
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        activateFollowUpChoice(
          FOLLOW_UP_OPTIONS[followUpSelectedIndex]?.timing ?? FOLLOW_UP_OPTIONS[0].timing,
        );
        return;
      }
      if (event.key === "Escape") {
        event.preventDefault();
        setFollowUpChoicesOpen(false);
        return;
      }
    }

    const hasModifier = event.altKey || event.ctrlKey || event.metaKey || event.shiftKey;
    if (!hasModifier && event.key === "ArrowUp" && inputHistory.length > 0 && pendingImages.length === 0) {
      const historyMatchesCurrentInput = inputHistorySignatureRef.current === inputHistorySignature;
      const activeHistoryIndex = historyMatchesCurrentInput ? historyIndex : null;
      const element = event.currentTarget;
      const selectionStart = element.selectionStart ?? 0;
      const cursorIsOnFirstLine = element.value.lastIndexOf("\n", Math.max(0, selectionStart - 1)) === -1;
      if (activeHistoryIndex !== null || input.length === 0 || cursorIsOnFirstLine) {
        event.preventDefault();
        const nextIndex = activeHistoryIndex === null
          ? inputHistory.length - 1
          : Math.max(0, activeHistoryIndex - 1);
        if (activeHistoryIndex === null) {
          inputHistorySignatureRef.current = inputHistorySignature;
          setHistoryDraft(input);
        }
        setHistoryIndex(nextIndex);
        applyHistoryInput(inputHistory[nextIndex] ?? "");
        return;
      }
    }

    const historyMatchesCurrentInput = inputHistorySignatureRef.current === inputHistorySignature;
    const activeHistoryIndex = historyMatchesCurrentInput ? historyIndex : null;
    if (!hasModifier && event.key === "ArrowDown" && activeHistoryIndex !== null) {
      const activeHistoryDraft = historyMatchesCurrentInput ? historyDraft : null;
      event.preventDefault();
      const nextIndex = activeHistoryIndex + 1;
      if (nextIndex < inputHistory.length) {
        setHistoryIndex(nextIndex);
        applyHistoryInput(inputHistory[nextIndex] ?? "");
      } else {
        applyHistoryInput(activeHistoryDraft ?? "", true);
      }
      return;
    }

    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void submitValue(input);
    }
  };

  const handleTextareaPaste = useCallback(
    (event: ClipboardEvent<HTMLTextAreaElement>) => {
      const clipboardImages = Array.from(event.clipboardData.items)
        .filter((item) => item.kind === "file")
        .map((item) => item.getAsFile())
        .filter((file): file is File => file !== null);
      if (clipboardImages.length === 0) {
        const plainPasteRequestedAt = plainPasteRequestedAtRef.current;
        plainPasteRequestedAtRef.current = null;
        if (
          plainPasteRequestedAt !== null
          && Date.now() - plainPasteRequestedAt <= PLAIN_PASTE_WINDOW_MS
        ) {
          return;
        }
        if (isShellMode) return;
        const text = event.clipboardData.getData("text/plain");
        if (!shouldConvertPaste(text, getPasteSnippetLimit())) return;
        event.preventDefault();
        setPasteSnippets((current) => [
          ...current,
          { id: `paste-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`, content: text },
        ]);
        setAttachmentMessage(null);
        return;
      }
      event.preventDefault();
      if (isShellMode) {
        setAttachmentMessage("Images cannot be attached to shell commands.");
        return;
      }
      appendFiles(clipboardImages, "clipboard");
    },
    [appendFiles, isShellMode],
  );

  const attachmentStatus =
    attachmentMessage ??
    (pendingImages.length > 0
      ? `${pendingImages.length} image${pendingImages.length === 1 ? "" : "s"} attached`
      : null);
  const handleComposerKeyDownCapture = (event: KeyboardEvent<HTMLFormElement>) => {
    composerActions.handleShortcut(event);
  };

  return (
    <form
      data-composer=""
      className="relative mx-auto w-full max-w-6xl shrink-0 px-3 py-2 md:px-8"
      onKeyDownCapture={handleComposerKeyDownCapture}
      onSubmit={(event) => {
        void handleSubmit(event);
      }}
    >
      <input
        ref={fileInputRef}
        type="file"
        name="image-upload"
        accept="image/png,image/jpeg,image/webp,image/heic,image/heif,.heic,.heif"
        multiple
        hidden
        onChange={(event) => {
          const files = event.target.files ? Array.from(event.target.files) : [];
          appendFiles(files, "picker");
          event.target.value = "";
        }}
      />

      {displayedQueuedFollowUps.length > 0 ? (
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
                    {item.failed
                      ? "Queued follow-up failed"
                      : item.kind === "background_result"
                        ? item.auto_wake === false
                          ? `Background result · ${item.task_id ?? ""} · send to continue`
                          : `Background result · ${item.task_id ?? ""} · will wake session`
                      : item.delivery === "checkpoint"
                        ? "Queued follow-up · after next checkpoint"
                        : "Queued follow-up · after assistant finishes"}
                  </span>
                  <span className="max-w-prose truncate text-xs text-muted-foreground">
                    {item.kind === "background_result"
                      ? (item.text.split("\n").find((line) => line.startsWith("command: ")) ?? "")
                      : item.text}
                    {imageCount > 0
                      ? ` · ${imageCount} image${imageCount === 1 ? "" : "s"}`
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
      ) : null}

      {previewIndex !== null && (
        <ImageLightbox
          images={pendingImages.map(({ file, previewUrl }) => ({ name: file.name, src: previewUrl }))}
          index={previewIndex}
          onIndexChange={setPreviewIndex}
          onClose={() => setPreviewIndex(null)}
        />
      )}

      <div
        data-composer-input-row=""
        data-shell={isShellMode ? "" : undefined}
        data-interactive={interactiveMode ? "" : undefined}
        data-processing={showProcessingAnimation ? "" : undefined}
        data-follow-up-ready={showFollowUpReadyAnimation ? "" : undefined}
        data-recording={recording ? "" : undefined}
        className={cn(
          "relative rounded-lg",
          inputStateBorder && INPUT_STATE_BORDER_CLASS[inputStateBorder],
          showFollowUpReadyAnimation && "animate-pulse",
        )}
      >
        <InputGroup variant="raised" hoverBorder={showHoverBorder} className="h-auto">
          {hasSnippets || pendingImages.length > 0 ? (
            <InputGroupAddon
              align="block-start"
              aria-label="Message attachments"
              className="max-h-56 flex-wrap items-stretch overflow-y-auto select-text [&_[data-slot=attachment]]:basis-56 [&_[data-slot=attachment]]:grow"
            >
              {pasteSnippets.length > 0 ? (
                <div
                  className="contents"
                  role="group"
                  aria-label="Pasted snippets"
                >
                  {pasteSnippets.map((snippet) => (
                    <PasteSnippetCard
                      key={snippet.id}
                      content={snippet.content}
                      onRemove={
                        composerInputAvailable
                          ? () => {
                            setPasteSnippets((current) => current.filter((item) => item.id !== snippet.id));
                            textareaRef.current?.focus();
                          }
                          : undefined
                      }
                    />
                  ))}
                </div>
              ) : null}
              {replySnippets.length > 0 ? (
                <div
                  className="contents"
                  role="group"
                  aria-label="Reply snippets"
                >
                  {replySnippets.map((snippet) => (
                    <ReplySnippetCard
                      key={snippet.id}
                      quote={snippet.quote}
                      comment={snippet.comment}
                      onRemove={
                        composerInputAvailable
                          ? () => {
                            setReplySnippets((current) => current.filter((item) => item.id !== snippet.id));
                            textareaRef.current?.focus();
                          }
                          : undefined
                      }
                    />
                  ))}
                </div>
              ) : null}
              {pendingImages.length > 0 ? (
                <div
                  className="contents"
                  role="group"
                  aria-label="Pending image attachments"
                >
                  {pendingImages.map((image, index) => (
                    <Attachment key={image.id}>
                      <button
                        type="button"
                        aria-label={`Preview ${image.file.name}`}
                        className="shrink-0 cursor-zoom-in rounded-sm focus-visible:ring-2 focus-visible:ring-ring"
                        onClick={() => setPreviewIndex(index)}
                      >
                        <img
                          src={image.previewUrl}
                          alt={image.file.name}
                          className="size-10 rounded-sm bg-muted object-contain"
                        />
                      </button>
                      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                        <Tooltip>
                          <TooltipTrigger asChild>
                            <span className="block max-w-full truncate text-xs text-foreground">
                              {image.file.name}
                            </span>
                          </TooltipTrigger>
                          <TooltipContent>{image.file.name}</TooltipContent>
                        </Tooltip>
                        <span className="text-xs text-muted-foreground">
                          {Math.max(1, Math.round(image.file.size / 1024))} KB
                        </span>
                      </div>
                      <AttachmentRemove
                        onRemove={() => removePendingImage(image.id)}
                        label={`Remove ${image.file.name}`}
                        disabled={!composerInputAvailable}
                      />
                    </Attachment>
                  ))}
                </div>
              ) : null}
            </InputGroupAddon>
          ) : null}
          {attachmentStatus ? (
            <div
              role="status"
              className={cn(
                "w-full px-3 text-xs",
                attachmentMessage ? "text-destructive" : "text-muted-foreground",
              )}
            >
              {attachmentStatus}
            </div>
          ) : null}
          {recording ? (
            <DictationTimeline
              className="w-full flex-none"
              getFrequencyData={getDictationFrequencyData}
              label="Recording audio… Ctrl+Space to stop"
            />
          ) : (
            <div className="relative flex w-full min-w-0 [&_textarea]:text-transparent [&_textarea]:caret-foreground [&_textarea]:wrap-anywhere [&_textarea]:selection:bg-primary/25">
              <div
                ref={highlightRef}
                className="pointer-events-none absolute inset-0 overflow-hidden px-2.5 py-2 text-base whitespace-pre-wrap wrap-anywhere text-foreground md:text-sm"
                aria-hidden="true"
              >
                {highlightSegments.map((segment, index) => (
                  <span
                    key={`highlight-${index}`}
                    data-highlight={segment.kind === "text" ? undefined : segment.kind}
                    className={segment.kind === "text" ? undefined : HIGHLIGHT_COLORS[segment.kind]}
                  >
                    {segment.text}
                  </span>
                ))}
              </div>
              <InputGroupTextarea
                ref={textareaRef}
                name="message"
                aria-label="Message"
                className="relative z-10 max-h-50 min-h-5 field-sizing-fixed overflow-y-auto"
                value={input}
                onChange={(event) => {
                  resetHistoryBrowsing();
                  if (attachmentMessage === DRAFT_CONFLICT) setAttachmentMessage(null);
                  setInput(event.target.value);
                  composerActions.clearPromptEnhancementError();
                  setCursorIndex(event.target.selectionStart ?? event.target.value.length);
                  autoResize();
                }}
                onClick={syncCursor}
                onKeyDown={handleKeyDown}
                onKeyUp={syncCursor}
                onPaste={handleTextareaPaste}
                onScroll={syncHighlightScroll}
                onSelect={syncCursor}
                placeholder={
                  sessionEnded
                    ? "Start a new session to continue..."
                    : isShellMode
                      ? "Run a shell command..."
                      : isProcessing
                        ? "Send a follow-up..."
                        : "Send a message..."
                }
                rows={1}
                disabled={!composerInputAvailable}
              />
            </div>
          )}
          {showProcessingAnimation || showFollowUpReadyAnimation ? (
            <span className="sr-only" role="status" aria-live="polite">
              {processingStatusLabel}
            </span>
          ) : null}
          {recording ? (
            <span className="sr-only" role="status" aria-live="polite">
              Recording dictation
            </span>
          ) : dictationState === "transcribing" ? (
            <span className="sr-only" role="status" aria-live="polite">
              Transcribing dictation
            </span>
          ) : null}
          <InputGroupAddon align="block-end" aria-label="Message actions" className="flex-wrap">
            <Tooltip>
              <TooltipTrigger asChild>
                <span data-action-tooltip-trigger="" className="inline-flex shrink-0">
                  <InputGroupButton
                    type="button"
                    variant="outline"
                    round
                    size="icon-sm"
                    disabled={!composerInputAvailable || Boolean(imagePickerRestriction)}
                    aria-label="Attach images"
                    onClick={openImagePicker}
                  >
                    <PlusIcon />
                  </InputGroupButton>
                </span>
              </TooltipTrigger>
              <TooltipContent side="top">
                {imagePickerRestriction ?? "Attach images"}
              </TooltipContent>
            </Tooltip>
            <ComposerActionButtons
              controller={composerActions}
              showStopButton={showActionStopButton}
              isInterrupting={isInterrupting}
              onInterrupt={onInterrupt}
              isShellMode={isShellMode}
              dictationState={dictationState}
              dictationUnavailableReason={dictationUnavailableReason}
              toggleDictation={toggleDictation}
            />
          </InputGroupAddon>
          {branchIndicator && (
            <div className="order-last flex min-w-0 w-full px-3 pb-2 @5xl/chat:hidden">
              {branchIndicator}
            </div>
          )}
        </InputGroup>
      </div>

      {isShellMode ? (
        <div className="mt-2 truncate px-2 text-xs text-muted-foreground">
          {shellCommandPreview
            ? "Enter will run this command in the workspace shell."
            : "Shell command mode: type a command after !"}
        </div>
      ) : null}

      <ComposerCompletionList completions={completions} applyCompletion={applyCompletion} />

      {followUpChoicesOpen ? (
        <div
          className={COMPLETIONS_PANEL_CLASS}
          role="menu"
          aria-label="Choose follow-up delivery"
        >
          {FOLLOW_UP_OPTIONS.map((option, index) => (
            <Button
              key={option.timing}
              type="button"
              variant={index === followUpSelectedIndex ? "secondary" : "ghost"}
              role="menuitem"
              data-active={index === followUpSelectedIndex ? "" : undefined}
              className="h-auto min-h-14 w-full shrink-0 items-center justify-between text-left whitespace-normal"
              disabled={!canDraftFollowUp}
              onMouseDown={(event) => {
                event.preventDefault();
              }}
              onMouseEnter={() => setFollowUpSelectedIndex(index)}
              onClick={() => {
                activateFollowUpChoice(option.timing);
              }}
            >
              <span className="flex min-w-0 flex-col items-start gap-0.5">
                <span className="text-xs">{option.label}</span>
                <span className="text-xs font-normal text-muted-foreground">
                  {option.description}
                </span>
              </span>
              <Badge variant={option.badgeVariant} data-kind={option.badgeKind}>
                {option.badge}
              </Badge>
            </Button>
          ))}
        </div>
      ) : null}

      {composerActions.promptEnhancementError ? (
        <div className="mt-2 px-2 text-xs text-destructive">
          {composerActions.promptEnhancementError}
        </div>
      ) : null}

    </form>
  );
});
