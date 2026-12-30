import { msg } from "@/i18n";
import {
  useCallback,
  useEffect,
  useImperativeHandle,
  useLayoutEffect,
  useRef,
  useState,
  type ClipboardEvent,
  type KeyboardEvent,
} from "react";
import { getComposerDraft, setComposerDraft } from "../../lib/composerDraft";
import {
  getPasteSnippetLimit,
  serializePasteMessage,
  shouldConvertPaste,
  type PasteSnippet,
} from "../../lib/pasteSnippets";
import { serializeReplyMessage, type ReplySnippet } from "../../lib/replySnippets";
import type { ComposerHandle, ComposerProps } from "./Composer";
import { useAttachmentKeys } from "./useAttachmentKeys";
import { useComposerActions } from "./ComposerActions";
import { useComposerHistory } from "./useComposerHistory";
import { useComposerDictation } from "./useComposerDictation";
import { useComposerImages } from "./useComposerImages";
import { useComposerSuggestions } from "./useComposerSuggestions";

const PLAIN_PASTE_WINDOW_MS = 1000;
export const NO_SPEECH = "No speech was detected.";
export const DRAFT_CONFLICT = "Clear the current draft before starting another command.";

export type ComposerEditor = ReturnType<typeof useComposerEditor>;

export function useComposerEditor({
  workspaceKey = null,
  workspaceFileIndexGeneration = null,
  workspaceFileIndexRevision = null,
  draftKey,
  inputHistory = [],
  supportsImageInputs,
  isProcessing = false,
  canInterrupt: showStopButton = false,
  dictationAvailable = false,
  dictationUnavailableReason = msg("session.chooseASpeechToTextProviderIn"),
  onTranscribeDictation,
  onEnhancePrompt,
  restoredInput = null,
  onRestoredInputConsumed,
}: ComposerProps, ref: React.ForwardedRef<ComposerHandle>, enabled: boolean) {
  const [input, setInput] = useState(() => getComposerDraft(draftKey));
  const nextReplyId = useRef(0);
  const [replySnippets, setReplySnippets] = useState<ReplySnippet[]>([]);
  const [pasteSnippets, setPasteSnippets] = useState<PasteSnippet[]>([]);
  const hasSnippets = replySnippets.length + pasteSnippets.length > 0;
  const buildMessageText = useCallback(
    (trimmed: string) =>
      serializePasteMessage(pasteSnippets, serializeReplyMessage(replySnippets, trimmed)),
    [pasteSnippets, replySnippets],
  );
  const [attachmentMessage, setAttachmentMessage] = useState<string | null>(null);
  const [cursorIndex, setCursorIndex] = useState(() => getComposerDraft(draftKey).length);
  const plainPasteRequestedAtRef = useRef<number | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const highlightRef = useRef<HTMLDivElement>(null);

  const images = useComposerImages(supportsImageInputs, textareaRef, setAttachmentMessage);
  const { pendingImages, appendFiles, removePendingImages } = images;
  const removeAttachments = useCallback((ids: string[]) => {
    setReplySnippets((current) => current.filter((item) => !ids.includes(item.id)));
    setPasteSnippets((current) => current.filter((item) => !ids.includes(item.id)));
    removePendingImages(ids);
  }, [removePendingImages]);
  const { trackAttachments, handleAttachmentKey, resetAttachmentUndo } = useAttachmentKeys(
    pasteSnippets, pendingImages, removeAttachments, input, replySnippets,
  );
  const editReplySnippet = (id: string, comment: string) => {
    resetAttachmentUndo();
    setReplySnippets((items) => items.map((item) => item.id === id ? { ...item, comment } : item));
  };
  const addPasteSnippet = useCallback((content: string) => {
    const id = `paste-${crypto.randomUUID()}`;
    trackAttachments([id]);
    setPasteSnippets((current) => [...current, { id, content }]);
  }, [trackAttachments]);
  const attachFiles = useCallback((...args: Parameters<typeof appendFiles>) => {
    trackAttachments(appendFiles(...args));
  }, [appendFiles, trackAttachments]);

  const autoResize = useCallback(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    if (!el.value) return;
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, []);

  const suggestions = useComposerSuggestions({
    input, cursorIndex, enabled, workspaceKey, workspaceFileIndexGeneration, workspaceFileIndexRevision,
  });
  const { isShellMode, completions: { closeCompletions } } = suggestions;

  const syncCursor = useCallback(() => {
    setCursorIndex(textareaRef.current?.selectionStart ?? 0);
  }, []);

  const syncHighlightScroll = useCallback(() => {
    if (!textareaRef.current || !highlightRef.current) return;
    // Exclude the native scrollbar from the mirror's wrapping width.
    const gutter = textareaRef.current.offsetWidth - textareaRef.current.clientWidth;
    highlightRef.current.style.right = `${gutter}px`;
    highlightRef.current.scrollTop = textareaRef.current.scrollTop;
    highlightRef.current.scrollLeft = textareaRef.current.scrollLeft;
  }, []);

  useEffect(() => {
    setComposerDraft(input, draftKey);
  }, [input, draftKey]);

  const applyInputState = useCallback(
    (nextInput: string, nextCursor: number) => {
      setInput(nextInput);
      setCursorIndex(nextCursor);
      closeCompletions();

      window.requestAnimationFrame(() => {
        const nextElement = textareaRef.current;
        if (!nextElement) return;
        nextElement.focus();
        if (nextElement.value !== nextInput) return;
        nextElement.selectionStart = nextCursor;
        nextElement.selectionEnd = nextCursor;
      });
    },
    [closeCompletions],
  );

  const { resetHistoryBrowsing, handleHistoryKey } = useComposerHistory(
    inputHistory, input, pendingImages.length, applyInputState,
  );

  useEffect(() => {
    if (attachmentMessage !== NO_SPEECH) return;
    const timer = window.setTimeout(() => setAttachmentMessage(null), 3000);
    return () => window.clearTimeout(timer);
  }, [attachmentMessage]);

  const insertDictationTranscript = useCallback(
    (transcript: string) => {
      const trimmedTranscript = transcript.trim();
      if (!trimmedTranscript) {
        setAttachmentMessage(NO_SPEECH);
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

  const recording = dictationState === "recording";
  // Measure after React commits the draft, including async clears and remounts.
  useLayoutEffect(() => {
    autoResize();
  }, [autoResize, input, recording]);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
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
    addReplySnippet: (quote: string, comment: string, range?: Range) => {
      const id = `reply-${nextReplyId.current++}`;
      trackAttachments([id]);
      setReplySnippets((current) => [...current, { id, quote, comment, range }]);
      textareaRef.current?.focus();
    },
  }));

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
    canSend: enabled,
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
  const promptEnhancementPending = composerActions.promptEnhancementPending;
  const composerInputAvailable = enabled && !promptEnhancementPending;
  useEffect(() => {
    if (!composerInputAvailable) {
      closeCompletions();
    }
  }, [closeCompletions, composerInputAvailable]);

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
    }, 0);
    return () => window.clearTimeout(timeoutId);
  }, [onRestoredInputConsumed, resetHistoryBrowsing, restoredInput]);

  const trackPlainPaste = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (
      (event.ctrlKey || event.metaKey) &&
      event.shiftKey &&
      (event.key.toLowerCase() === "v" || event.code === "KeyV")
    ) {
      plainPasteRequestedAtRef.current = Date.now();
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
        addPasteSnippet(text);
        setAttachmentMessage(null);
        return;
      }
      event.preventDefault();
      if (isShellMode) {
        setAttachmentMessage(msg("session.imagesCannotBeAttachedToShellCommands"));
        return;
      }
      attachFiles(clipboardImages, "clipboard");
    },
    [addPasteSnippet, attachFiles, isShellMode],
  );

  return {
    input, setInput, cursorIndex, setCursorIndex, textareaRef, highlightRef,
    replySnippets, setReplySnippets, editReplySnippet, pasteSnippets, setPasteSnippets, hasSnippets,
    attachmentMessage, setAttachmentMessage, buildMessageText, images, suggestions,
    syncCursor, syncHighlightScroll, applyInputState, resetHistoryBrowsing,
    handleHistoryKey, attachFiles, handleAttachmentKey, trackPlainPaste, handleTextareaPaste, composerActions, composerInputAvailable,
    dictationState, toggleDictation, getDictationFrequencyData, recording, dictationUnavailableReason,
  };
}
