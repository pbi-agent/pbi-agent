import { msg } from "@/i18n";
import { WorkspaceHidden } from "../../hooks/workspaceHidden";
import { useContext, useCallback, useEffect, useRef, useState } from "react";
import { createWavRecorder, type WavRecorder } from "../../lib/audioRecorder";
import type { ComposerDictationState } from "./ComposerActions";

function dictationErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof DOMException) {
    if (error.name === "NotAllowedError" || error.name === "SecurityError") {
      return msg("session.microphonePermissionWasDenied");
    }
    if (error.name === "NotFoundError" || error.name === "DevicesNotFoundError") {
      return msg("session.noMicrophoneWasFound");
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
          msg("session.chooseASpeechToTextProviderIn"),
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
        dictationErrorMessage(error, msg("session.unableToStartDictationRecording")),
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
        dictationErrorMessage(error, msg("session.unableToTranscribeDictation")),
      );
    } finally {
      setDictationState("idle");
    }
  }, [insertDictationTranscript, onTranscribeDictation, setAttachmentMessage]);

  const hidden = useContext(WorkspaceHidden);
  useEffect(() => {
    if (hidden && dictationState === "recording") void stopDictation();
  }, [hidden, dictationState, stopDictation]);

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

  useEffect(() => {
    return () => {
      void dictationRecorderRef.current?.cancel();
      dictationRecorderRef.current = null;
    };
  }, []);

  return { dictationState, toggleDictation, getDictationFrequencyData };
}
