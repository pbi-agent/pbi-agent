import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import { WorkspaceHidden } from "../../hooks/workspaceHidden";
import {
  useContext,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  ArrowUpIcon,
  BadgeDollarSignIcon,
  MicIcon,
  SquareIcon,
  PenLineIcon,
} from "lucide-react";
import { cn } from "../../lib/utils";
import { LoadingSpinner } from "../shared/LoadingSpinner";
import { InputGroupButton } from "../ui/input-group";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";

export type ComposerDictationState = "idle" | "recording" | "transcribing";

type ComposerActionShortcutEvent = Pick<KeyboardEvent, "preventDefault" | "stopPropagation"> & {
  key: string;
  code: string;
  ctrlKey: boolean;
  altKey: boolean;
  metaKey: boolean;
  shiftKey: boolean;
  repeat: boolean;
};

interface UseComposerActionsParams {
  input: string;
  hasSnippets?: boolean;
  canSend: boolean;
  isProcessing: boolean;
  showStopButton: boolean;
  isShellMode: boolean;
  dictationState: ComposerDictationState;
  dictationAvailable: boolean;
  hasDictationHandler: boolean;
  onEnhancePrompt?: (text: string) => Promise<string>;
  getCurrentInput: () => string;
  applyEnhancedPrompt: (text: string) => void;
  toggleDictation: () => void;
}

export interface ComposerActionsController {
  canSubmit: boolean;
  canStartDictation: boolean;
  showDictationAction: boolean;
  canEnhancePrompt: boolean;
  showEnhancePromptAction: boolean;
  promptEnhancementPending: boolean;
  promptEnhancementError: string | null;
  clearPromptEnhancementError: () => void;
  enhancePrompt: () => Promise<void>;
  handleShortcut: (event: ComposerActionShortcutEvent) => boolean;
  isPromptEnhancementPending: () => boolean;
}

interface ComposerActionButtonsProps {
  controller: ComposerActionsController;
  showStopButton: boolean;
  isInterrupting?: boolean;
  onInterrupt?: () => void;
  isShellMode: boolean;
  dictationState: ComposerDictationState;
  dictationUnavailableReason: string | null;
  toggleDictation: () => void;
}

const composerShortcutKeys = "Control+Shift+E Control+Shift+Space";

function isComposerActionShortcut(
  event: ComposerActionShortcutEvent,
): boolean {
  const key = event.key.toLowerCase();
  return (
    event.ctrlKey &&
    !event.altKey &&
    !event.metaKey &&
    event.shiftKey &&
    !event.repeat &&
    (key === "e" || event.code === "KeyE" || key === " " || key === "spacebar" || event.code === "Space")
  );
}

export function useComposerActions({
  input,
  hasSnippets = false,
  canSend,
  isProcessing,
  showStopButton,
  isShellMode,
  dictationState,
  dictationAvailable,
  hasDictationHandler,
  onEnhancePrompt,
  getCurrentInput,
  applyEnhancedPrompt,
  toggleDictation,
}: UseComposerActionsParams): ComposerActionsController {
  const [promptEnhancementPending, setPromptEnhancementPending] = useState(false);
  const [promptEnhancementError, setPromptEnhancementError] = useState<string | null>(null);
  const hidden = useContext(WorkspaceHidden);
  const promptEnhancementPendingRef = useRef(false);

  const inputIsEmpty = input.trim().length === 0;
  const trimmedStart = input.trimStart();
  const inputStartsCommand = trimmedStart.startsWith("/") || trimmedStart.startsWith("!");
  const dictationInProgress = dictationState !== "idle";
  const showDictationAction =
    !showStopButton && !isShellMode && ((inputIsEmpty && !hasSnippets) || dictationInProgress);
  const canStartDictation =
    canSend && inputIsEmpty && !hasSnippets && dictationAvailable && hasDictationHandler;
  const showEnhancePromptAction =
    Boolean(onEnhancePrompt) &&
    canSend &&
    !isProcessing &&
    !showStopButton &&
    !isShellMode &&
    !inputIsEmpty &&
    !inputStartsCommand;
  const canEnhancePrompt = showEnhancePromptAction && !promptEnhancementPending;
  const canSubmit = canSend && !promptEnhancementPending;

  const clearPromptEnhancementError = useCallback(() => {
    setPromptEnhancementError(null);
  }, []);

  const enhancePrompt = useCallback(async () => {
    if (promptEnhancementPendingRef.current) return;
    const currentInput = getCurrentInput();
    const trimmed = currentInput.trim();
    const currentTrimmedStart = currentInput.trimStart();
    if (
      !onEnhancePrompt ||
      !canSend ||
      isProcessing ||
      showStopButton ||
      !trimmed ||
      currentTrimmedStart.startsWith("/") ||
      currentTrimmedStart.startsWith("!")
    ) {
      return;
    }

    promptEnhancementPendingRef.current = true;
    setPromptEnhancementPending(true);
    setPromptEnhancementError(null);
    try {
      const enhancedText = await onEnhancePrompt(currentInput);
      applyEnhancedPrompt(enhancedText);
    } catch (error) {
      setPromptEnhancementError(
        error instanceof Error
          ? error.message
          : msg("session.unableToEnhanceThePrompt"),
      );
    } finally {
      promptEnhancementPendingRef.current = false;
      setPromptEnhancementPending(false);
    }
  }, [
    applyEnhancedPrompt,
    canSend,
    getCurrentInput,
    isProcessing,
    onEnhancePrompt,
    showStopButton,
  ]);

  useEffect(() => {
    if (!promptEnhancementError) return undefined;
    const timeoutId = window.setTimeout(() => {
      setPromptEnhancementError(null);
    }, 5000);
    return () => window.clearTimeout(timeoutId);
  }, [promptEnhancementError]);

  const handleShortcut = useCallback(
    (event: ComposerActionShortcutEvent) => {
      if (!isComposerActionShortcut(event)) return false;
      if (dictationState !== "recording" && !showDictationAction && !canEnhancePrompt) {
        return false;
      }

      event.preventDefault();
      event.stopPropagation();
      if (dictationState === "recording" || showDictationAction) {
        toggleDictation();
        return true;
      }
      void enhancePrompt();
      return true;
    },
    [
      canEnhancePrompt,
      dictationState,
      enhancePrompt,
      showDictationAction,
      toggleDictation,
    ],
  );

  useEffect(() => {
    if (hidden) return;
    // Clicking the conversation clears textarea focus. While recording the
    // textarea is unmounted, so stop must also work from other focus targets.
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.defaultPrevented || !isComposerActionShortcut(event)) return;
      if (dictationState !== "recording") {
        if (event.target !== document.body || !canSend) return;
        if (document.querySelector('[role="dialog"], [role="alertdialog"], dialog[open]')) return;
      }
      handleShortcut(event);
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [hidden, canSend, dictationState, handleShortcut]);

  const isPromptEnhancementPending = useCallback(
    () => promptEnhancementPendingRef.current,
    [],
  );

  return useMemo(
    () => ({
      canSubmit,
      canStartDictation,
      showDictationAction,
      canEnhancePrompt,
      showEnhancePromptAction,
      promptEnhancementPending,
      promptEnhancementError,
      clearPromptEnhancementError,
      enhancePrompt,
      handleShortcut,
      isPromptEnhancementPending,
    }),
    [
      canEnhancePrompt,
      canStartDictation,
      canSubmit,
      clearPromptEnhancementError,
      enhancePrompt,
      handleShortcut,
      isPromptEnhancementPending,
      promptEnhancementError,
      promptEnhancementPending,
      showDictationAction,
      showEnhancePromptAction,
    ],
  );
}

export function ComposerActionButtons({
  controller,
  showStopButton,
  isInterrupting = false,
  onInterrupt,
  isShellMode,
  dictationState,
  dictationUnavailableReason,
  toggleDictation,
}: ComposerActionButtonsProps) {
  const { t: msg } = useTranslation("ui");
  const dictationButtonLabel =
    dictationState === "recording"
      ? msg("session.stopDictationRecording")
      : dictationState === "transcribing"
        ? msg("session.transcribingDictation")
        : msg("session.startDictation");
  const dictationTooltip =
    dictationState === "recording"
      ? msg("session.recordingDictationToStop", { value0: msg("session.composerShortcut") })
      : dictationState === "transcribing"
        ? msg("session.dictationProgress")
        : controller.canStartDictation
          ? msg("session.dictateAMessage", { value0: msg("session.composerShortcut") })
          : dictationUnavailableReason ??
            msg("session.chooseASpeechToTextProviderIn");
  const dictationButtonDisabled =
    dictationState === "transcribing" ||
    (dictationState === "idle" && !controller.canStartDictation);

  return (
      <div className="flex items-center gap-1">
        {showStopButton ? (
          <Tooltip>
            <TooltipTrigger asChild>
              <span data-input-tooltip-trigger="" className="inline-flex shrink-0">
                <InputGroupButton
                  type="button"
                  aria-label={msg("session.interruptCurrentRun")}
                  variant="destructive"
                  round
                  disabled={isInterrupting}
                  onClick={onInterrupt}
                  size="icon-sm"
                >
                  <SquareIcon
                    aria-hidden="true"
                    fill="currentColor"
                    strokeWidth={0}
                  />
                </InputGroupButton>
              </span>
            </TooltipTrigger>
            <TooltipContent side="top">
              {isInterrupting ? msg("session.interruptingCurrentRun") : msg("session.stopTheCurrentRun")}
            </TooltipContent>
          </Tooltip>
        ) : controller.showDictationAction ? (
          <Tooltip>
            <TooltipTrigger asChild>
              <span data-input-tooltip-trigger="" className="inline-flex shrink-0">
                <InputGroupButton
                  type="button"
                  aria-label={dictationButtonLabel}
                  aria-keyshortcuts={composerShortcutKeys}
                  aria-pressed={dictationState === "recording"}
                  variant={dictationState === "recording" ? "destructive" : "default"}
                  data-state={dictationState}
                  round
                  className={cn(
                    dictationState === "transcribing" && "cursor-progress",
                  )}
                  disabled={dictationButtonDisabled}
                  onClick={toggleDictation}
                  size="icon-sm"
                >
                  {dictationState === "transcribing" ? (
                    <LoadingSpinner size="sm" />
                  ) : (
                    <MicIcon aria-hidden="true" />
                  )}
                </InputGroupButton>
              </span>
            </TooltipTrigger>
            <TooltipContent side="top">{dictationTooltip}</TooltipContent>
          </Tooltip>
        ) : (
          <>
            {controller.showEnhancePromptAction ? (
              <Tooltip>
                <TooltipTrigger asChild>
                  <span data-input-tooltip-trigger="" className="inline-flex shrink-0">
                    <InputGroupButton
                      type="button"
                      aria-label={
                        controller.promptEnhancementPending
                          ? msg("session.enhancingPrompt")
                          : msg("session.enhancePrompt")
                      }
                      aria-keyshortcuts={composerShortcutKeys}
                      variant="secondary"
                      round
                      className={cn(
                        controller.promptEnhancementPending && "cursor-progress",
                      )}
                      disabled={!controller.canEnhancePrompt}
                      onClick={() => {
                        void controller.enhancePrompt();
                      }}
                      size="icon-sm"
                    >
                      {controller.promptEnhancementPending ? (
                        <LoadingSpinner size="sm" />
                      ) : (
                        <PenLineIcon aria-hidden="true" />
                      )}
                    </InputGroupButton>
                  </span>
                </TooltipTrigger>
                <TooltipContent side="top">
                  {controller.promptEnhancementPending
                    ? msg("session.enhancementProgress")
                    : msg("session.enhancePromptShortcut", { value0: msg("session.composerShortcut") })}
                </TooltipContent>
              </Tooltip>
            ) : null}
            <Tooltip>
              <TooltipTrigger asChild>
                <span data-input-tooltip-trigger="" className="inline-flex shrink-0">
                  <InputGroupButton
                    type="submit"
                    aria-label={isShellMode ? msg("session.runCommand") : msg("session.sendMessage")}
                    variant="default"
                    round
                    disabled={!controller.canSubmit}
                    size="icon-sm"
                  >
                    {isShellMode ? <BadgeDollarSignIcon /> : <ArrowUpIcon />}
                  </InputGroupButton>
                </span>
              </TooltipTrigger>
              <TooltipContent side="top">
                {isShellMode ? msg("session.runCommandEnter") : msg("session.sendEnter")}
              </TooltipContent>
            </Tooltip>
          </>
        )}
      </div>
  );
}