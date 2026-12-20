import { useCallback, useEffect, useRef, useState } from "react";
import { createWavRecorder, type WavRecorder } from "../../lib/audioRecorder";
import { isComposerActionShortcut, type ComposerDictationState } from "./ComposerActions";

function dictationErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof DOMException) {
    if (error.name === "NotAllowedError" || error.name === "SecurityError") {
      return "Microphone permission was denied.";
    }
    if (error.name === "NotFoundError" || error.name === "DevicesNotFoundError") {
      return "No microphone was found.";
    }
  }
  return error instanceof Error ? error.message : fallback;
}

export function useComposerDictation({
  dictationAvailable, dictationUnavailableReason, onTranscribeDictation,
  insertDictationTranscript, setAttachmentMessage,
}: {
  dictationAvailable: boolean;
  dictationUnavailableReason: string | null;
  onTranscribeDictation?: (file: File) => Promise<string>;
  insertDictationTranscript: (transcript: string) => void;
  setAttachmentMessage: (message: string | null) => void;
}) {
  const [dictationState, setDictationState] = useState<ComposerDictationState>("idle");
  const dictationRecorderRef = useRef<WavRecorder | null>(null);

  const startDictation = useCallback(async () => {
    if (!dictationAvailable || !onTranscribeDictation) {
      setAttachmentMessage(
        dictationUnavailableReason ??
          "Choose a speech-to-text provider in Settings to use dictation.",
      );
      return;
    }

    setAttachmentMessage(null);
    try {
      const recorder = await createWavRecorder();
      dictationRecorderRef.current = recorder;
      setDictationState("recording");
    } catch (error) {
      dictationRecorderRef.current = null;
      setDictationState("idle");
      setAttachmentMessage(
        dictationErrorMessage(error, "Unable to start dictation recording."),
      );
    }
  }, [dictationAvailable, dictationUnavailableReason, onTranscribeDictation, setAttachmentMessage]);

  const stopDictation = useCallback(async () => {
    const recorder = dictationRecorderRef.current;
    if (!recorder) {
      setDictationState("idle");
      return;
    }

    dictationRecorderRef.current = null;
    setDictationState("transcribing");
    try {
      const file = await recorder.stop();
      const transcript = await onTranscribeDictation?.(file);
      insertDictationTranscript(transcript ?? "");
    } catch (error) {
      setAttachmentMessage(
        dictationErrorMessage(error, "Unable to transcribe dictation."),
      );
    } finally {
      setDictationState("idle");
    }
  }, [insertDictationTranscript, onTranscribeDictation, setAttachmentMessage]);

  const toggleDictation = useCallback(() => {
    if (dictationState === "recording") {
      void stopDictation();
      return;
    }
    if (dictationState === "idle") {
      void startDictation();
    }
  }, [dictationState, startDictation, stopDictation]);

  const getDictationFrequencyData = useCallback(
    () => dictationRecorderRef.current?.getFrequencyData() ?? null,
    [],
  );

  // While recording, the textarea (and its key-capture) is replaced by the
  // recording timeline, so the stop shortcut is handled at the document level instead.
  useEffect(() => {
    if (dictationState !== "recording") return;
    const handleKeyDown = (event: globalThis.KeyboardEvent) => {
      if (!isComposerActionShortcut(event) || event.defaultPrevented) return;
      event.preventDefault();
      void stopDictation();
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [dictationState, stopDictation]);

  useEffect(() => {
    return () => {
      void dictationRecorderRef.current?.cancel();
      dictationRecorderRef.current = null;
    };
  }, []);

  return { dictationState, toggleDictation, getDictationFrequencyData };
}
