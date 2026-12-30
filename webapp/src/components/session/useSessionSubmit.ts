import { msg } from "@/i18n";
import { useEffect, useRef, useState } from "react";
import { useWorkspaceNavigate } from "../../hooks/useWorkspaceNavigate";
import {
  expandSessionInput,
  runSessionShellCommand,
  sendSessionMessage,
  uploadSavedSessionFiles,
  uploadSavedSessionImages,
} from "../../api";
import type { CreateSessionRequest } from "../../api-types.generated";
import { getSavedSessionKey, useSessionStore } from "../../store";
import type { SessionRecord } from "../../types";
import type { NewSessionPlace } from "./useNewSessionPlace";

const NEW_SESSION_COMMAND = "/new";

function normalizeSessionCommand(value: string): string {
  return value.trim().toLowerCase().split(/\s+/).filter(Boolean).join(" ");
}

export function useSessionSubmit({
  routeSessionId, sessionId: currentSessionId, selectedSavedProfileId,
  interactiveMode, includeToolHistory, createSession, setStatusOpen, folder: currentFolder, place,
}: {
  routeSessionId: string | undefined;
  sessionId: string | null | undefined;
  selectedSavedProfileId: string | null;
  interactiveMode: boolean;
  includeToolHistory: boolean;
  createSession: (options: CreateSessionRequest) => Promise<SessionRecord>;
  setStatusOpen: (open: boolean) => void;
  /** Where the current session works, or a new one unless `place` says otherwise. */
  folder: string | null;
  place: NewSessionPlace;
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

  const startSession = async () => {
    const worktree = place.request();
    const created = await createSession({
      ...(selectedSavedProfileId ? { profile_id: selectedSavedProfileId } : {}),
      ...(worktree ? { worktree } : {}),
    });
    return { sessionId: created.session_id, folder: created.worktree_path ?? currentFolder };
  };

  const ensureDraftSession = async () => {
    const sessionId = routeSessionId ?? currentSessionId;
    return sessionId ? { sessionId, folder: currentFolder } : startSession();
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
    files?: File[];
    followUpDelivery?: "checkpoint" | "after_finish";
    subAgentId?: string;
  }) => {
    if (submitInFlightRef.current) return;
    submitInFlightRef.current = true;
    setDirectSubmitPending(true);
    try {
      const { text, images, files = [], followUpDelivery } = payload;
      const hasAttachments = images.length + files.length > 0;
      setInputWarnings([]);
      if (normalizeSessionCommand(text) === "/status") {
        if (hasAttachments) {
          throw new Error(msg("session.statusCommandsCannotIncludeAttachments"));
        }
        setStatusOpen(true);
        return;
      }
      if (normalizeSessionCommand(text) === NEW_SESSION_COMMAND) {
        if (followUpDelivery) {
          throw new Error(msg("session.newSessionCommandsCannotBeSentAs"));
        }
        if (hasAttachments) {
          throw new Error(msg("session.newSessionCommandsCannotIncludeAttachments"));
        }
        await startSession();
        return;
      }
      if (text.startsWith("!")) {
        if (followUpDelivery) {
          throw new Error(msg("session.shellCommandsCannotBeSentAsFollow"));
        }
        if (hasAttachments) {
          throw new Error(msg("session.shellCommandsCannotIncludeAttachments"));
        }
        const command = text.slice(1).trim();
        if (!command) {
          throw new Error(msg("session.shellCommandMustBeANonEmpty"));
        }
        const { sessionId } = await ensureDraftSession();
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
      // Mentioned files are looked up where the session works.
      const { sessionId, folder } = await ensureDraftSession();
      const expanded = text.startsWith("/")
        ? { text, file_paths: [], image_paths: [], warnings: [] }
        : await expandSessionInput(folder, text);
      if (expanded.warnings.length > 0) {
        setInputWarnings(expanded.warnings);
      }
      const uploadedImageIds = await uploadImagesForCurrentSession(images, sessionId);
      const session = await sendSessionMessage(sessionId, {
        text: expanded.text,
        file_paths: expanded.file_paths,
        image_paths: Array.from(new Set(expanded.image_paths)),
        image_upload_ids: uploadedImageIds,
        ...(files.length ? { file_upload_ids: await uploadSavedSessionFiles(sessionId, files) } : {}),
        profile_id: selectedSavedProfileId,
        interactive_mode: interactiveMode,
        include_tool_history: includeToolHistory,
        follow_up_delivery: followUpDelivery ?? null,
        ...(payload.subAgentId ? { sub_agent_id: payload.subAgentId } : {}),
      });
      // A child steer never starts a parent turn or changes its input state.
      if (payload.subAgentId) return;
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
