import { useEffect, useRef, useState } from "react";
import { useWorkspaceNavigate } from "../../hooks/useWorkspaceNavigate";
import {
  expandSessionInput,
  runSessionShellCommand,
  sendSessionMessage,
  uploadSavedSessionImages,
} from "../../api";
import { getSavedSessionKey, useSessionStore } from "../../store";

const NEW_SESSION_COMMAND = "/new";

function normalizeSessionCommand(value: string): string {
  return value.trim().toLowerCase().split(/\s+/).filter(Boolean).join(" ");
}

export function useSessionSubmit({
  routeSessionId, sessionId: currentSessionId, selectedSavedProfileId,
  interactiveMode, includeToolHistory, createSession, setStatusOpen,
}: {
  routeSessionId: string | undefined;
  sessionId: string | null | undefined;
  selectedSavedProfileId: string | null;
  interactiveMode: boolean;
  includeToolHistory: boolean;
  createSession: (options: { profile_id?: string }) => Promise<{ session_id: string }>;
  setStatusOpen: (open: boolean) => void;
}) {
  const navigate = useWorkspaceNavigate();
  const attachLiveSession = useSessionStore((state) => state.attachLiveSession);
  const [inputWarnings, setInputWarnings] = useState<string[]>([]);
  const submitInFlightRef = useRef(false);
  const [directSubmitPending, setDirectSubmitPending] = useState(false);

  useEffect(() => {
    if (inputWarnings.length === 0) return undefined;
    const timeoutId = window.setTimeout(() => setInputWarnings([]), 5000);
    return () => window.clearTimeout(timeoutId);
  }, [inputWarnings]);

  const ensureDraftSession = async (): Promise<string> => {
    const existingSessionId = routeSessionId ?? currentSessionId;
    if (existingSessionId) return existingSessionId;
    const created = await createSession({
      ...(selectedSavedProfileId ? { profile_id: selectedSavedProfileId } : {}),
    });
    return created.session_id;
  };

  const uploadImagesForCurrentSession = async (images: File[], sessionId: string) => {
    if (images.length === 0) return [];
    return (await uploadSavedSessionImages(sessionId, images)).map(
      (image) => image.upload_id,
    );
  };

  const handleSubmit = async (payload: {
    text: string;
    images: File[];
    followUpDelivery?: "checkpoint" | "after_finish";
  }) => {
    if (submitInFlightRef.current) return;
    submitInFlightRef.current = true;
    setDirectSubmitPending(true);
    try {
      const { text, images, followUpDelivery } = payload;
      setInputWarnings([]);
      if (normalizeSessionCommand(text) === "/status") {
        if (images.length > 0) {
          throw new Error("Status commands cannot include image attachments.");
        }
        setStatusOpen(true);
        return;
      }
      if (normalizeSessionCommand(text) === NEW_SESSION_COMMAND) {
        if (followUpDelivery) {
          throw new Error("New session commands cannot be sent as follow-ups.");
        }
        if (images.length > 0) {
          throw new Error("New session commands cannot include image attachments.");
        }
        await createSession({
          ...(selectedSavedProfileId ? { profile_id: selectedSavedProfileId } : {}),
        });
        return;
      }
      if (text.startsWith("!")) {
        if (followUpDelivery) {
          throw new Error("Shell commands cannot be sent as follow-ups while the assistant is processing.");
        }
        if (images.length > 0) {
          throw new Error("Shell commands cannot include image attachments.");
        }
        const command = text.slice(1).trim();
        if (!command) {
          throw new Error("Shell command must be a non-empty string.");
        }
        const sessionId = await ensureDraftSession();
        if (!routeSessionId) {
          void navigate(`/sessions/${encodeURIComponent(sessionId)}`, { replace: true });
        }
        const session = await runSessionShellCommand(sessionId, { command });
        attachLiveSession(getSavedSessionKey(sessionId), session, {
          preserveItems: true,
          preserveEventCursor: true,
        });
        return;
      }
      if (text.startsWith("/")) {
        const sessionId = await ensureDraftSession();
        const uploadedImageIds = await uploadImagesForCurrentSession(images, sessionId);
        const session = await sendSessionMessage(sessionId, {
          text,
          file_paths: [],
          image_paths: [],
          image_upload_ids: uploadedImageIds,
          profile_id: selectedSavedProfileId,
          interactive_mode: interactiveMode,
          include_tool_history: includeToolHistory,
          follow_up_delivery: followUpDelivery ?? null,
        });
        attachLiveSession(getSavedSessionKey(sessionId), session, {
          preserveItems: true,
          preserveEventCursor: true,
        });
        if (!routeSessionId) {
          void navigate(`/sessions/${encodeURIComponent(sessionId)}`, { replace: true });
        }
        return;
      }

      const expanded = await expandSessionInput(text);
      if (expanded.warnings.length > 0) {
        setInputWarnings(expanded.warnings);
      }
      const sessionId = await ensureDraftSession();
      const uploadedImageIds = await uploadImagesForCurrentSession(images, sessionId);
      const session = await sendSessionMessage(sessionId, {
        text: expanded.text,
        file_paths: expanded.file_paths,
        image_paths: Array.from(new Set(expanded.image_paths)),
        image_upload_ids: uploadedImageIds,
        profile_id: selectedSavedProfileId,
        interactive_mode: interactiveMode,
        include_tool_history: includeToolHistory,
        follow_up_delivery: followUpDelivery ?? null,
      });
      attachLiveSession(getSavedSessionKey(sessionId), session, {
        preserveItems: true,
        preserveEventCursor: true,
      });
      if (!routeSessionId) {
        void navigate(`/sessions/${encodeURIComponent(sessionId)}`, { replace: true });
      }
    } finally {
      submitInFlightRef.current = false;
      setDirectSubmitPending(false);
    }
  };

  return { handleSubmit, directSubmitPending, inputWarnings };
}
