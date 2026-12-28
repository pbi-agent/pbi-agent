import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import { ChevronRightIcon, PaperclipIcon, TerminalIcon } from "lucide-react";
import { forwardRef, useCallback, useLayoutEffect, useRef, type KeyboardEvent, type SyntheticEvent } from "react";
import { cn } from "../../lib/utils";
import type { QueuedFollowUp } from "../../types";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { InputGroup, InputGroupButton, InputGroupTextarea } from "../ui/input-group";
import { PulseGrid } from "../ui/pulse-grid";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";
import { ComposerActionButtons } from "./ComposerActions";
import { COMPLETIONS_PANEL_CLASS, ComposerCompletionList } from "./ComposerCompletionList";
import { DictationTimeline } from "./DictationTimeline";
import { ImageLightbox } from "./ImageLightbox";
import { HIGHLIGHT_COLORS } from "./promptHighlights";
import { ComposerAttachments } from "./ComposerAttachments";
import { ComposerQueue } from "./ComposerQueue";
import { ComposerSuggestion } from "./ComposerSuggestion";
import { useComposerCompletionKeys } from "./useComposerCompletionKeys";
import { DRAFT_CONFLICT, NO_SPEECH, useComposerEditor, type ComposerEditor } from "./useComposerEditor";
import { FOLLOW_UP_OPTIONS, useComposerSubmission, type FollowUpTiming } from "./useComposerSubmission";

export interface ComposerHandle {
  suggest: (text: string) => void;
  focus: () => void;
  addReplySnippet: (quote: string, comment: string, range?: Range) => void;
}

export interface ComposerProps {
  inputEnabled: boolean;
  sessionEnded: boolean;
  liveSessionId: string | null;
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
  onSubmit: (payload: { text: string; images: File[]; files?: File[]; followUpDelivery?: FollowUpTiming }) => Promise<void>;
  onSendQueuedFollowUp?: (id: string) => Promise<void> | void;
  onCancelQueuedFollowUp?: (id: string) => Promise<void> | void;
  isSendingQueuedFollowUp?: boolean;
  canInterrupt?: boolean;
  isInterrupting?: boolean;
  dictationAvailable?: boolean;
  dictationUnavailableReason?: string | null;
  onTranscribeDictation?: (file: File) => Promise<string>;
  onEnhancePrompt?: (text: string) => Promise<string>;
  /** A likely next message, offered but never sent by itself. */
  nextPrompt?: string | null;
  restoredInput?: string | null;
  onRestoredInputConsumed?: () => void;
  onInterrupt?: () => void;
}

type ComposerInputStateBorder = "shell" | "processing" | "recording";

const INPUT_STATE_BORDER_CLASS: Record<ComposerInputStateBorder, string> = {
  shell: "*:data-[slot=input-group]:border-chart-4",
  processing: "*:data-[slot=input-group]:border-primary/70",
  recording: "*:data-[slot=input-group]:border-destructive/50",
};

type PickerInput = HTMLInputElement & {
  showPicker?: () => void;
};

function useFilePicker(composerInputAvailable: boolean, isShellMode: boolean) {
  const fileInputRef = useRef<PickerInput>(null);

  const filePickerRestriction = isShellMode
    ? msg("session.filesCannotBeAttachedToShellCommands")
    : null;

  const openFilePicker = useCallback(() => {
    if (!composerInputAvailable || filePickerRestriction) return;
    const inputElement = fileInputRef.current;
    if (!inputElement) {
      return;
    }

    if (typeof inputElement.showPicker === "function") {
      inputElement.showPicker();
      return;
    }

    inputElement.click();
  }, [composerInputAvailable, filePickerRestriction]);

  return { fileInputRef, filePickerRestriction, openFilePicker };
}

function composerAvailability({
  liveSessionId, canCreateSession = false, inputEnabled, sessionEnded, isSubmitting, canQueueFollowUp = false,
}: ComposerProps) {
  const canSend =
    (Boolean(liveSessionId) || canCreateSession) && inputEnabled && !sessionEnded && !isSubmitting;
  const canDraftFollowUp =
    Boolean(liveSessionId)
    && canQueueFollowUp
    && !inputEnabled
    && !sessionEnded
    && !isSubmitting;
  return { canSend, canDraftFollowUp };
}

function composerPresentation(
  { isProcessing = false, sessionEnded, canInterrupt: showStopButton = false }: ComposerProps,
  editor: ComposerEditor,
  { canSend, canDraftFollowUp }: ReturnType<typeof composerAvailability>,
) {
  const { input, hasSnippets, dictationState, composerInputAvailable } = editor;
  const { isShellMode } = editor.suggestions;
  const { promptEnhancementPending } = editor.composerActions;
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
  // One state border at a time. The hover border is gated on the same value: it
  // has the same specificity as a state border and must not override it.
  const inputStateBorder: ComposerInputStateBorder | null = showProcessingAnimation
    ? "processing"
    : dictationState === "recording"
      ? "recording"
      : isShellMode
        ? "shell"
        : null;
  const showHoverBorder = composerInputAvailable && inputStateBorder === null;
  const processingStatusLabel = promptEnhancementPending
    ? msg("session.enhancingPrompt")
    : showFollowUpReadyAnimation
      ? msg("session.assistantIsWorkingYouCanDraftA")
      : msg("session.assistantIsProcessing");
  return {
    showActionStopButton, showFollowUpReadyAnimation, showProcessingAnimation, inputStateBorder,
    showHoverBorder, processingStatusLabel,
  };
}

function composerSuggestion(session: ComposerProps, editor: ComposerEditor, canSend: boolean) {
  const { input, hasSnippets, images, dictationState, composerActions } = editor;
  const suggestion = canSend && !session.isProcessing && !session.queuedFollowUps?.length
    && !input && !hasSnippets && !images.pendingImages.length && dictationState === "idle"
    && !composerActions.promptEnhancementPending ? session.nextPrompt : null;

  const editSuggestion = () => {
    if (!suggestion) return;
    editor.resetHistoryBrowsing();
    editor.setAttachmentMessage(null);
    editor.applyInputState(suggestion, suggestion.length);
  };
  return { suggestion, editSuggestion };
}

export const Composer = forwardRef<ComposerHandle, ComposerProps>(function Composer(props, ref) {
  const { t: msg } = useTranslation("ui");
  const {
    sessionEnded, interactiveMode, isProcessing, isInterrupting = false, onInterrupt,
  } = props;
  const availability = composerAvailability(props);
  const { canSend, canDraftFollowUp } = availability;
  const editor = useComposerEditor(props, ref, canSend || canDraftFollowUp);
  const {
    input, composerActions, composerInputAvailable,
    dictationState, toggleDictation, getDictationFrequencyData, recording, dictationUnavailableReason,
    handleHistoryKey, attachFiles, handleAttachmentKey, trackPlainPaste,
  } = editor;
  const { pendingImages, previewIndex, setPreviewIndex } = editor.images;
  const { completions, isShellMode, shellCommandPreview } = editor.suggestions;
  const {
    showActionStopButton, showFollowUpReadyAnimation, showProcessingAnimation, inputStateBorder,
    showHoverBorder, processingStatusLabel,
  } = composerPresentation(props, editor, availability);
  const {
    submitValue, followUpChoicesOpen, followUpSelectedIndex, setFollowUpSelectedIndex,
    activateFollowUpChoice, handleFollowUpKey,
  } = useComposerSubmission(editor, props, canSend, canDraftFollowUp);
  const { applyCompletion, handleCompletionKey } = useComposerCompletionKeys(editor, submitValue);
  const { fileInputRef, filePickerRestriction, openFilePicker } = useFilePicker(
    composerInputAvailable, isShellMode,
  );

  const handleSubmit = async (event?: SyntheticEvent<HTMLFormElement, SubmitEvent>) => {
    event?.preventDefault();
    await submitValue(input);
  };

  const { suggestion, editSuggestion } = composerSuggestion(props, editor, canSend);

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (suggestion && event.key === "Tab" && !event.shiftKey && !event.altKey
      && !event.ctrlKey && !event.metaKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      editSuggestion();
      return;
    }
    trackPlainPaste(event);
    if (handleCompletionKey(event) || handleFollowUpKey(event) || handleAttachmentKey(event)) return;
    handleHistoryKey(event);
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void submitValue(input);
    }
  };

  const handleComposerKeyDownCapture = (event: KeyboardEvent<HTMLFormElement>) => {
    composerActions.handleShortcut(event);
  };

  return (
    <form
      data-composer=""
      className="relative w-full"
      onKeyDownCapture={handleComposerKeyDownCapture}
      onSubmit={(event) => {
        void handleSubmit(event);
      }}
    >
      <input
        ref={fileInputRef}
        type="file"
        name="file-upload"
        multiple
        hidden
        onChange={(event) => {
          const files = event.target.files ? Array.from(event.target.files) : [];
          attachFiles(files, "picker");
          event.target.value = "";
          editor.textareaRef.current?.focus();
        }}
      />

      <ComposerQueue session={props} editor={editor} />

      {previewIndex !== null && (
        <ImageLightbox
          images={pendingImages.filter((item) => item.previewUrl).map(({ file, previewUrl }) => ({ name: file.name, src: previewUrl }))}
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
        )}
      >
        <InputGroup variant="raised" hoverBorder={showHoverBorder} className="h-auto flex-col">
          <ComposerAttachments editor={editor} />
          <div
            className="flex w-full min-w-0 cursor-text items-end p-1"
            // The free space around the text belongs to the prompt too.
            onClick={(event) => {
              if (!(event.target as HTMLElement).closest("button")) editor.textareaRef.current?.focus();
            }}
          >
            <PromptGlyph
              shell={isShellMode}
              working={showProcessingAnimation || showFollowUpReadyAnimation}
              available={composerInputAvailable}
            />
            {recording ? (
              <DictationTimeline
                getFrequencyData={getDictationFrequencyData}
                label={msg("session.recordingAudioToStop", { value0: msg("session.composerShortcut") })}
              />
            ) : (
              <ComposerTextarea
                editor={editor}
                sessionEnded={sessionEnded}
                isProcessing={isProcessing}
                suggestion={suggestion}
                editSuggestion={editSuggestion}
                handleKeyDown={handleKeyDown}
              />
            )}
            {showProcessingAnimation || showFollowUpReadyAnimation ? (
              <span className="sr-only" role="status" aria-live="polite">
                {processingStatusLabel}
              </span>
            ) : null}
            {recording ? (
              <span className="sr-only" role="status" aria-live="polite">
                {msg("session.recordingDictation")}
              </span>
            ) : dictationState === "transcribing" ? (
              <span className="sr-only" role="status" aria-live="polite">
                {msg("session.transcribingDictation")}
              </span>
            ) : null}
            <div role="group" aria-label={msg("session.messageActions")} className="flex h-9 shrink-0 items-center gap-1 pr-0.5">
              <Tooltip>
                <TooltipTrigger asChild>
                  <span data-action-tooltip-trigger="" className="inline-flex shrink-0">
                    <InputGroupButton
                      type="button"
                      round
                      size="icon-sm"
                      disabled={!composerInputAvailable || Boolean(filePickerRestriction)}
                      aria-label={msg("session.attachFiles")}
                      onClick={openFilePicker}
                    >
                      <PaperclipIcon />
                    </InputGroupButton>
                  </span>
                </TooltipTrigger>
                <TooltipContent side="top">
                  {filePickerRestriction ?? msg("session.attachFiles")}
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
            </div>
          </div>
        </InputGroup>
      </div>

      {isShellMode ? (
        <div className="truncate pt-2 pl-9 text-xs text-muted-foreground">
          {shellCommandPreview
            ? msg("session.enterWillRunThisCommandInThe")
            : msg("session.shellCommandModeTypeACommandAfter")}
        </div>
      ) : null}

      <ComposerCompletionList completions={completions} applyCompletion={applyCompletion} />

      {followUpChoicesOpen ? (
        <div
          className={COMPLETIONS_PANEL_CLASS}
          role="menu"
          aria-label={msg("session.chooseFollowUpDelivery")}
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
        <div className="pt-2 pl-9 text-xs text-destructive">
          {composerActions.promptEnhancementError}
        </div>
      ) : null}

    </form>
  );
});

/** Marks the prompt like the ones above it, and shows what the prompt is up to. */
function PromptGlyph({ shell, working, available }: { shell: boolean; working: boolean; available: boolean }) {
  return (
    <span
      aria-hidden="true"
      data-prompt-glyph={working ? "working" : shell ? "shell" : "idle"}
      className={cn(
        "flex h-9 w-5 shrink-0 items-center justify-center transition-colors *:size-3.5",
        shell && !working ? "text-usage-amber" : working || available ? "text-primary" : "text-muted-foreground",
      )}
    >
      {working ? <PulseGrid /> : shell ? <TerminalIcon /> : <ChevronRightIcon />}
    </span>
  );
}

function ComposerTextarea({ editor, sessionEnded, isProcessing, suggestion, editSuggestion, handleKeyDown }: {
  suggestion?: string | null;
  editSuggestion: () => void;
  editor: ComposerEditor;
  sessionEnded: boolean;
  isProcessing?: boolean;
  handleKeyDown: React.KeyboardEventHandler<HTMLTextAreaElement>;
}) {
  const { t: msg } = useTranslation("ui");
  const {
    input, setInput, setCursorIndex, textareaRef, highlightRef, attachmentMessage, setAttachmentMessage,
    composerActions, composerInputAvailable, resetHistoryBrowsing, autoResize, syncCursor, syncHighlightScroll,
    handleTextareaPaste,
  } = editor;
  const { isShellMode, highlightSegments } = editor.suggestions;

  const hasHighlights = highlightSegments.some((segment) => segment.kind !== "text");

  useLayoutEffect(() => {
    if (hasHighlights) syncHighlightScroll();
  }, [hasHighlights, input, syncHighlightScroll]);

  return (
    <div
      className={cn(
        "relative flex min-w-0 flex-1 [&_textarea]:wrap-anywhere [&_textarea]:selection:bg-primary/25 [&_textarea]:transition-none",
        suggestion && "grid grid-cols-1",
        hasHighlights && "[&_textarea]:text-transparent [&_textarea]:caret-foreground",
      )}
    >
      {hasHighlights && (
        <div
          ref={highlightRef}
          data-component="composer-highlights"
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
          {/* Unlike a textarea, pre-wrap collapses the final empty line. */}
          {input.endsWith("\n") && "\u200b"}
        </div>
      )}
      <InputGroupTextarea
        ref={textareaRef}
        name="message"
        aria-label="Message"
        className="relative z-10 col-start-1 row-start-1 max-h-50 min-h-5 field-sizing-fixed overflow-y-auto"
        value={input}
        onChange={(event) => {
          resetHistoryBrowsing();
          if (attachmentMessage === DRAFT_CONFLICT || attachmentMessage === NO_SPEECH) {
            setAttachmentMessage(null);
          }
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
        placeholder={suggestion ? undefined :
          sessionEnded
            ? msg("session.startANewSessionToContinue")
            : isShellMode
              ? msg("session.runAShellCommand")
              : isProcessing
                ? msg("session.sendAFollowUp")
                : msg("session.sendAMessage")
        }
        rows={1}
        disabled={!composerInputAvailable}
      />
      {suggestion && <ComposerSuggestion text={suggestion} onEdit={editSuggestion} />}
    </div>
  );
}
