import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangleIcon,
  ArrowLeftIcon,
  CheckIcon,
  ChevronDownIcon,
  CpuIcon,
  HistoryIcon,
  LayoutDashboardIcon,
  PanelRightIcon,
  SquareTerminalIcon,
  LayersIcon,
  ChevronRightIcon,
  ListChecksIcon,
} from "lucide-react";
import { AppSidebarLayout } from "../AppSidebar";
import {
  ApiError,
  cancelQueuedFollowUp,
  killBackgroundTask,
  createSession,
  enhancePrompt,
  expandSessionInput,
  fetchConfigBootstrap,
  fetchSessionDetail,
  fetchSessions,
  fetchWorkspaceFileTree,
  forkSession,
  interruptSession,
  interruptSessionToolCall,
  runSessionShellCommand,
  sendQueuedFollowUp,
  sendSessionMessage,
  setActiveModelProfile,
  setSessionProfile,
  submitSessionQuestionResponse,
  refreshWorkspaceFileTree,
  transcribeSttAudio,
  uploadSavedSessionImages,
} from "../../api";
import { BackgroundTasksPanel } from "./BackgroundTasksPanel";
import { TodoPanel, findTodoFilePaths } from "./TodoPanel";
import { TerminalPanel } from "../terminal/TerminalPanel";
import { useTerminalStore } from "../terminal/terminalStore";
import { LOCAL_STT_PROVIDER_ID } from "../../types";
import type {
  HistoryItem,
  LiveSession,
  LocalSttStatus,
  ModelProfileView,
  ProviderView,
  SessionDetailPayload,
  TimelineItem,
  LiveSessionSnapshot,
  ProcessingState,
  SessionRecord,
  UserQuestionAnswer,
  WorkspaceFileTreePayload,
} from "../../types";
import {
  getSavedSessionKey,
  type SubAgentState,
  useSessionStore,
} from "../../store";
import { useSidebarStore } from "../../hooks/useSidebar";
import {
  localSttDownloadPercent,
  useLocalSttStatus,
} from "../../hooks/useLocalSttStatus";
import { cn } from "../../lib/utils";
import {
  projectMainTimelineItems,
  projectSubAgentTimelineItems,
  timelineItemSubAgentId,
  type TimelineProjection,
} from "../../sessionTimelineProjection";
import { useSessionEvents } from "../../hooks/useSessionEvents";
import { useExpandableSidePanel } from "../../hooks/useExpandableSidePanel";
import { ConnectionBadge } from "./ConnectionBadge";
import { SessionStatusDialog } from "./SessionStatusDialog";
import { RunHistory } from "./RunHistory";
import { SessionTimeline } from "./SessionTimeline";
import { UsageBar } from "./UsageBar";
import type { FormResponse } from "../../api-types.generated";
import { InteractionFormPanel } from "./InteractionFormPanel";
import { UserQuestionsPanel } from "./UserQuestionsPanel";
import { BranchIndicator } from "./BranchIndicator";
import { Composer, type ComposerHandle } from "./Composer";
import { WorkspaceChanges } from "./WorkspaceChanges";
import { SessionActionsContext } from "./sessionActions";
import { ReplySelectionPopover, type ReplyPopoverHandle } from "./ReplySelectionPopover";
import { WorkspaceFileTreePanel } from "./WorkspaceFileTreePanel";
import {
  WorkspaceRootContext,
  OpenWorkspaceFileLinkContext,
  workspaceFileTargetForLink,
  type WorkspaceFileReveal,
} from "./workspaceFileLinks";
import {
  WORKSPACE_FILE_TREE_STALE_TIME_MS,
  workspaceFileTreeRefetchInterval,
  workspaceFileTreeQueryKey,
} from "./workspaceFileTreeQueries";
import { WorkspaceBadge } from "../WorkspaceBadge";
import { TruncatedText } from "../TruncatedText";
import { Alert, AlertDescription } from "../ui/alert";
import { Button } from "../ui/button";
import {
  ResizableHandle,
  ResizablePanel,
  ResizablePanelGroup,
} from "../ui/resizable";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "../ui/dropdown-menu";
import { EmptyState } from "../shared/EmptyState";
import { Separator } from "../ui/separator";
import { Toggle } from "../ui/toggle";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";

type SubAgentDisplayMap = Record<string, {
  title: string;
  status: string;
  intent?: string | null;
  turnElapsedSeconds?: number | null;
}>;

const EMPTY_TIMELINE_ITEMS: TimelineItem[] = [];
const TOOL_HISTORY_SHORTCUT = "Alt+Shift+H";
const WORKSPACE_EXPLORER_SHORTCUT = "Alt+Shift+E";
const TODO_SHORTCUT = "Alt+Shift+T";
const NEW_SESSION_COMMAND = "/new";

function normalizeSessionCommand(value: string): string {
  return value.trim().toLowerCase().split(/\s+/).filter(Boolean).join(" ");
}

function formatAltShiftShortcut(key: string): string {
  const platform = typeof navigator === "undefined" ? "" : navigator.platform;
  const isMac = /Mac|iP(hone|od|ad)/.test(platform);
  return isMac ? `⌥⇧${key.toUpperCase()}` : `Alt+Shift+${key.toUpperCase()}`;
}

function matchesAltShiftShortcut(event: KeyboardEvent, key: string): boolean {
  const normalizedKey = key.toLowerCase();
  const keyMatches =
    event.key.toLowerCase() === normalizedKey
    || event.code.toLowerCase() === `key${normalizedKey}`;
  return (
    keyMatches
    && event.altKey
    && event.shiftKey
    && !event.repeat
    && !event.ctrlKey
    && !event.metaKey
  );
}

function localSttUnavailableReason(status: LocalSttStatus | undefined): string {
  switch (status?.state) {
    case undefined:
      return "Checking the on-device speech model.";
    case "downloading":
      return `The on-device speech model is downloading (${localSttDownloadPercent(status)}%).`;
    case "unsupported":
      return "On-device speech-to-text is not available on this platform. Choose another provider in Settings.";
    default:
      return "The on-device speech model is not installed. Open Speech-to-text in Settings to download it.";
  }
}

function providerHasCredentials(provider: ProviderView): boolean {
  if (provider.auth_mode === "api_key") {
    return provider.has_secret;
  }
  return provider.auth_status.session_status === "connected";
}

function useTimelineDisplayProjection(
  items: TimelineItem[],
  routeSubAgentId: string | null,
): { items: TimelineItem[]; itemsVersion: string } {
  const routeKey = routeSubAgentId ? `sub-agent:${routeSubAgentId}` : "main";
  const projection: TimelineProjection = useMemo(
    () => routeSubAgentId
      ? projectSubAgentTimelineItems(items, routeSubAgentId)
      : projectMainTimelineItems(items),
    [items, routeSubAgentId],
  );
  return {
    items: projection.items,
    itemsVersion: JSON.stringify([routeKey, projection.signature]),
  };
}

function useSubAgentDisplayMap(
  subAgents: Record<string, SubAgentState>,
  routeSubAgentId: string | null,
): SubAgentDisplayMap {
  return useMemo(() => {
    if (routeSubAgentId) {
      const selected = subAgents[routeSubAgentId] ?? {
        title: routeSubAgentId,
        status: "completed",
      };
      return {
        [routeSubAgentId]: {
          title: selected.title,
          status: selected.status,
          intent: selected.intent ?? null,
          turnElapsedSeconds: selected.turnUsage?.elapsedSeconds ?? null,
        },
      };
    }
    return Object.fromEntries(
      Object.entries(subAgents).map(([subAgentId, subAgent]) => [
        subAgentId,
        {
          title: subAgent.title,
          status: subAgent.status,
          intent: subAgent.intent ?? null,
          turnElapsedSeconds: subAgent.turnUsage?.elapsedSeconds ?? null,
        },
      ]),
    );
  }, [routeSubAgentId, subAgents]);
}

function useSubAgentItemMap(items: TimelineItem[]): Record<string, TimelineItem[]> {
  return useMemo(() => {
    const subAgentItems: Record<string, TimelineItem[]> = {};
    for (const item of items) {
      const subAgentId = timelineItemSubAgentId(item);
      if (!subAgentId) continue;
      subAgentItems[subAgentId] = [...(subAgentItems[subAgentId] ?? []), item];
    }
    return subAgentItems;
  }, [items]);
}

const CHANGE_DOT_CLASS =
  "pointer-events-none absolute top-1 right-1 size-2 rounded-full bg-primary ring-2 ring-background";

type SidePanel = "files" | WorkspaceFileReveal | "background" | "terminal" | "todo" | null;

// Keep the outgoing view mounted only while its width is transitioning.
function useSidePanelTransition(visiblePanel: SidePanel) {
  const elementRef = useRef<HTMLDivElement>(null);
  const [renderedPanel, setRenderedPanel] = useState(visiblePanel);
  if (visiblePanel !== null && visiblePanel !== renderedPanel) {
    setRenderedPanel(visiblePanel);
  }

  useLayoutEffect(() => {
    if (visiblePanel !== null || renderedPanel === null) return;
    const animations = elementRef.current?.getAnimations?.() ?? [];
    let cancelled = false;
    void Promise.allSettled(animations.map(animation => animation.finished)).then(() => {
      if (!cancelled) setRenderedPanel(null);
    });
    return () => { cancelled = true; };
  }, [visiblePanel, renderedPanel]);

  return { renderedPanel, elementRef };
}

function isFilesSidePanel(panel: SidePanel): boolean {
  return panel === "files" || (panel !== null && typeof panel === "object");
}

export function SessionPage({
  workspaceRoot,
  workspaceKey,
  supportsImageInputs,
}: {
  workspaceRoot: string | undefined;
  workspaceKey?: string | undefined;
  supportsImageInputs: boolean;
}) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const { sessionId: routeSessionId, subAgentId: routeSubAgentId } = useParams<{
    sessionId?: string;
    subAgentId?: string;
  }>();
  const isSubAgentRoute = Boolean(routeSessionId && routeSubAgentId);
  const [statusOpen, setStatusOpen] = useState(false);
  const [inputWarnings, setInputWarnings] = useState<string[]>([]);
  const [pendingProfileId, setPendingProfileId] = useState<string | null>(null);
  const [interactiveMode, setInteractiveMode] = useState(() =>
    (window.localStorage.getItem("pbi-agent.interactive-mode") ?? "true") === "true",
  );
  const [includeToolHistory, setIncludeToolHistory] = useState(() =>
    window.localStorage.getItem("pbi-agent.include-tool-history") === "true",
  );
  const composerRef = useRef<ComposerHandle>(null);
  const replyRef = useRef<ReplyPopoverHandle>(null);
  const sessionActions = useMemo(() => ({
    suggest: (text: string) => composerRef.current?.suggest(text),
    reply: (quote: string, trigger: HTMLElement) => replyRef.current?.open(quote, trigger),
  }), []);
  const submitInFlightRef = useRef(false);
  const [directSubmitPending, setDirectSubmitPending] = useState(false);
  const [sidePanel, setSidePanel] = useState<SidePanel>(
    () => (useTerminalStore.getState().open ? "terminal" : null),
  );
  const fileTreeOpen = isFilesSidePanel(sidePanel);
  const backgroundPanelOpen = sidePanel === "background";
  const terminalPanelOpen = sidePanel === "terminal";
  const todoPanelOpen = sidePanel === "todo";
  const terminalRequestedOpen = useTerminalStore((state) => state.open);
  const setTerminalRequestedOpen = useTerminalStore((state) => state.setOpen);
  useEffect(() => {
    if (terminalRequestedOpen) setSidePanel("terminal");
  }, [terminalRequestedOpen]);
  useEffect(() => {
    if (sidePanel !== "terminal" && useTerminalStore.getState().open) {
      setTerminalRequestedOpen(false);
    }
  }, [sidePanel, setTerminalRequestedOpen]);
  const setFileTreeOpen = useCallback(
    (next: boolean | ((current: boolean) => boolean)) => {
      setSidePanel((current) => {
        const isOpen = isFilesSidePanel(current);
        const open = typeof next === "function" ? next(isOpen) : next;
        return open === isOpen ? current : open ? "files" : null;
      });
    },
    [],
  );
  const refreshedEndedLiveSessionsRef = useRef<Set<string>>(new Set());
  const isSidebarOpen = useSidebarStore((state) => state.isOpen);
  const workspaceQueryKey = workspaceKey ?? workspaceRoot ?? null;
  const workspaceFileTreeKey = useMemo(
    () => workspaceFileTreeQueryKey(workspaceQueryKey),
    [workspaceQueryKey],
  );
  const toolHistoryShortcutLabel = formatAltShiftShortcut("H");
  const workspaceExplorerShortcutLabel = formatAltShiftShortcut("E");
  const todoShortcutLabel = formatAltShiftShortcut("T");

  const routeSessionKey = routeSessionId
    ? getSavedSessionKey(routeSessionId)
    : null;

  const activeSessionKey = useSessionStore((state) => {
    if (routeSessionId) {
      return state.sessionIndex[routeSessionId] ?? getSavedSessionKey(routeSessionId);
    }
    return state.activeSessionKey;
  });
  const selectedRouteSessionKey =
    routeSessionId ? (activeSessionKey ?? routeSessionKey) : null;

  const sessionState = useSessionStore((state) =>
    selectedRouteSessionKey ? state.sessionsByKey[selectedRouteSessionKey] ?? null : null,
  );
  const setActiveSession = useSessionStore((state) => state.setActiveSession);
  const hydrateSavedSession = useSessionStore((state) => state.hydrateSavedSession);
  const attachLiveSession = useSessionStore((state) => state.attachLiveSession);
  const hydrateLiveSnapshot = useSessionStore((state) => state.hydrateLiveSnapshot);
  const updateRuntimeFromSession = useSessionStore((state) => state.updateRuntimeFromSession);
  const consumeRestoredInput = useSessionStore((state) => state.consumeRestoredInput);

  useEffect(() => {
    setActiveSession(selectedRouteSessionKey);
  }, [selectedRouteSessionKey, setActiveSession]);

  const sessionsQuery = useQuery({
    queryKey: ["sessions"],
    queryFn: () => fetchSessions(),
    refetchInterval: 12_000,
  });

  const sessionDetailQuery = useQuery({
    queryKey: ["session", routeSessionId],
    queryFn: () => fetchSessionDetail(routeSessionId!),
    enabled: Boolean(routeSessionId),
    retry: false,
  });

  const configQuery = useQuery({
    queryKey: ["config-bootstrap"],
    queryFn: fetchConfigBootstrap,
    staleTime: 30_000,
  });

  const workspaceFileTreeSummaryQuery = useQuery({
    queryKey: workspaceFileTreeKey,
    queryFn: fetchWorkspaceFileTree,
    // Sole poller for this key; WorkspaceFileTreePanel observes without an interval.
    refetchInterval: workspaceFileTreeRefetchInterval(fileTreeOpen),
    staleTime: WORKSPACE_FILE_TREE_STALE_TIME_MS,
  });

  // Read the tree from the cache on click so file-tree refreshes don't change the
  // context value and re-render every timeline entry.
  const openWorkspaceFileLink = useCallback((href: string, mode?: "diff" | "raw") => {
    const tree = client.getQueryData<WorkspaceFileTreePayload>(workspaceFileTreeKey);
    const knownFiles = new Set(tree?.items.map((item) => item.path));
    const target = workspaceFileTargetForLink(href, window.location.origin, knownFiles, workspaceRoot);
    if (target === null) return false;
    setSidePanel({ ...target, mode, workspaceKey: workspaceQueryKey });
    return true;
  }, [client, workspaceFileTreeKey, workspaceQueryKey, workspaceRoot]);

  const changedFiles = useMemo(
    () => workspaceFileTreeSummaryQuery.data?.items.filter(item => item.git_status != null) ?? [],
    [workspaceFileTreeSummaryQuery.data?.items],
  );
  const changedWorkspaceFileCount = changedFiles.length;
  const todoFilePaths = useMemo(
    () =>
      findTodoFilePaths(
        (workspaceFileTreeSummaryQuery.data?.items ?? [])
          .filter((item) => item.git_status !== "D")
          .map((item) => item.path),
      ),
    [workspaceFileTreeSummaryQuery.data?.items],
  );
  const showTodoChangeDot = useMemo(
    () => todoFilePaths.length > 0 && workspaceFileTreeSummaryQuery.data?.items.some(
      (item) => item.git_status != null && todoFilePaths.includes(item.path),
    ),
    [todoFilePaths, workspaceFileTreeSummaryQuery.data?.items],
  );
  const showWorkspaceFileTreeChangeDot = !fileTreeOpen && changedWorkspaceFileCount > 0;
  const changedWorkspaceFileLabel =
    changedWorkspaceFileCount === 1 ? "changed file" : "changed files";
  const workspaceExplorerTooltip = fileTreeOpen
    ? `Workspace explorer open. ${workspaceExplorerShortcutLabel} to close.`
    : showWorkspaceFileTreeChangeDot
      ? `Workspace explorer closed. ${changedWorkspaceFileCount} ${changedWorkspaceFileLabel}. `
        + `${workspaceExplorerShortcutLabel} to open.`
      : `Workspace explorer closed. Show workspace files. ${workspaceExplorerShortcutLabel} to open.`;

  const createSessionMutation = useMutation({
    mutationFn: createSession,
    onSuccess: (session) => {
      hydrateSavedSession(session.session_id, []);
      void client.invalidateQueries({ queryKey: ["sessions"] });
      void navigate(`/sessions/${encodeURIComponent(session.session_id)}`, { replace: true });
    },
  });

  const forkSessionMutation = useMutation({
    mutationFn: ({ sessionId, messageId }: { sessionId: string; messageId: string }) =>
      forkSession(sessionId, messageId),
    onSuccess: (session) => {
      hydrateSavedSession(session.session_id, []);
      void client.invalidateQueries({ queryKey: ["sessions"] });
      void navigate(`/sessions/${encodeURIComponent(session.session_id)}`);
    },
  });

  const sendInputMutation = useMutation({
    mutationFn: (payload: {
      text: string;
      file_paths: string[];
      image_paths: string[];
      image_upload_ids: string[];
      profile_id?: string | null;
      interactive_mode?: boolean;
      include_tool_history?: boolean;
      follow_up_delivery?: "checkpoint" | "after_finish" | null;
    }) => {
      const sessionId = routeSessionId ?? sessionState?.sessionId;
      if (!sessionId) throw new Error("No session available.");
      return sendSessionMessage(sessionId, payload);
    },
    onSuccess: (session) => {
      if (!selectedRouteSessionKey) return;
      if (routeSessionId) {
        attachLiveSession(selectedRouteSessionKey, session, {
          preserveItems: true,
          preserveEventCursor: true,
        });
        return;
      }
      updateRuntimeFromSession(selectedRouteSessionKey, session);
    },
  });

  const questionResponseMutation = useMutation({
    mutationFn: (response: UserQuestionAnswer[] | FormResponse) => {
      const sessionId = routeSessionId ?? sessionState?.sessionId;
      if (!sessionId || !sessionState?.pendingUserQuestions) {
        throw new Error("No pending assistant questions.");
      }
      const payload = {
        prompt_id: sessionState.pendingUserQuestions.prompt_id,
        answers: Array.isArray(response) ? response : [],
        form_response: Array.isArray(response) ? undefined : response,
      };
      return submitSessionQuestionResponse(sessionId, payload);
    },
    onSuccess: (session) => {
      if (selectedRouteSessionKey) {
        updateRuntimeFromSession(selectedRouteSessionKey, session);
      }
    },
  });

  const shellCommandMutation = useMutation({
    mutationFn: (payload: { command: string }) => {
      const sessionId = routeSessionId ?? sessionState?.sessionId;
      if (!sessionId) throw new Error("No session available.");
      return runSessionShellCommand(sessionId, payload);
    },
    onSuccess: (session) => {
      if (selectedRouteSessionKey) {
        updateRuntimeFromSession(selectedRouteSessionKey, session);
      }
    },
  });

  const interruptMutation = useMutation({
    mutationFn: () => {
      const sessionId = routeSessionId ?? sessionState?.sessionId;
      if (!sessionId) throw new Error("No session available.");
      return interruptSession(sessionId);
    },
    onSuccess: (session) => {
      if (selectedRouteSessionKey) {
        updateRuntimeFromSession(selectedRouteSessionKey, session);
      }
    },
  });

  const interruptShellToolMutation = useMutation({
    mutationFn: (callId: string) => {
      const sessionId = routeSessionId ?? sessionState?.sessionId;
      if (!sessionId) throw new Error("No session available.");
      return interruptSessionToolCall(
        sessionId,
        callId,
        routeSubAgentId ?? null,
      );
    },
    onSuccess: (session) => {
      if (selectedRouteSessionKey) {
        updateRuntimeFromSession(selectedRouteSessionKey, session);
      }
    },
  });
  const requestShellToolInterrupt = interruptShellToolMutation.mutate;

  const sendQueuedFollowUpMutation = useMutation({
    mutationFn: (followUpId: string) => {
      const sessionId = routeSessionId ?? sessionState?.sessionId;
      if (!sessionId) throw new Error("No session available.");
      return sendQueuedFollowUp(sessionId, followUpId);
    },
    onSuccess: (session) => {
      if (selectedRouteSessionKey) {
        attachLiveSession(selectedRouteSessionKey, session, {
          preserveItems: true,
          preserveEventCursor: true,
        });
      }
    },
  });

  const cancelQueuedFollowUpMutation = useMutation({
    mutationFn: (followUpId: string) => {
      const sessionId = routeSessionId ?? sessionState?.sessionId;
      if (!sessionId) throw new Error("No session available.");
      return cancelQueuedFollowUp(sessionId, followUpId);
    },
    onSuccess: (session) => {
      if (selectedRouteSessionKey) {
        updateRuntimeFromSession(selectedRouteSessionKey, session);
      }
    },
  });

  // Foreground shell calls are listed in the panel too, but the topbar dot
  // keeps meaning "background work is running".
  const runningBackgroundTaskCount = (sessionState?.backgroundTasks ?? [])
    .filter((task) => task.status === "running" && task.mode !== "foreground").length;
  const killBackgroundTaskMutation = useMutation({
    mutationFn: (taskId: string) => {
      const sessionId = routeSessionId ?? sessionState?.sessionId;
      if (!sessionId) throw new Error("No session available.");
      return killBackgroundTask(sessionId, taskId);
    },
    onSuccess: (session) => {
      if (selectedRouteSessionKey) {
        updateRuntimeFromSession(selectedRouteSessionKey, session);
      }
    },
  });

  const setSessionProfileMutation = useMutation({
    mutationFn: ({
      sessionId,
      profileId,
    }: {
      sessionId?: string | null;
      profileId: string | null;
    }) => {
      if (sessionId) return setSessionProfile(sessionId, profileId);
      throw new Error("No session available.");
    },
    onSuccess: (session) => {
      const targetKey = session.session_id
        ? getSavedSessionKey(session.session_id)
        : selectedRouteSessionKey;
      if (targetKey) {
        updateRuntimeFromSession(targetKey, session);
      }
      void client.invalidateQueries({ queryKey: ["sessions"] });
      if (session.session_id) {
        void client.invalidateQueries({ queryKey: ["session", session.session_id] });
      }
    },
  });

  const setActiveProfileMutation = useMutation({
    mutationFn: ({
      profileId,
      configRevision,
    }: {
      profileId: string | null;
      configRevision: string;
    }) => setActiveModelProfile(profileId, configRevision),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: ["config-bootstrap"] }),
        client.invalidateQueries({ queryKey: ["bootstrap"] }),
      ]);
    },
  });

  const updateSessionRecordCaches = useCallback((updatedSession: SessionRecord) => {
    client.setQueriesData<SessionRecord[] | undefined>({ queryKey: ["sessions"] }, (sessions) =>
      (sessions ?? []).map((session) =>
        session.session_id === updatedSession.session_id ? updatedSession : session,
      ),
    );
    client.setQueryData<SessionDetailPayload | undefined>(
      ["session", updatedSession.session_id],
      (detail) => (detail ? { ...detail, session: updatedSession } : detail),
    );
    void client.invalidateQueries({ queryKey: ["sessions"] });
    void client.invalidateQueries({ queryKey: ["session", updatedSession.session_id] });
  }, [client]);

  const enhancePromptMutation = useMutation({
    mutationFn: (payload: { text: string; session_id: string | null }) =>
      enhancePrompt(payload),
    onSuccess: (result) => {
      if (result.session) {
        updateSessionRecordCaches(result.session);
      }
    },
  });

  useEffect(() => {
    window.localStorage.setItem("pbi-agent.interactive-mode", String(interactiveMode));
  }, [interactiveMode]);

  useEffect(() => {
    window.localStorage.setItem(
      "pbi-agent.include-tool-history",
      String(includeToolHistory),
    );
  }, [includeToolHistory]);

  useEffect(() => {
    if (isSubAgentRoute) return undefined;

    const handleBehaviorShortcut = (event: KeyboardEvent) => {
      if (
        event.key === "Tab"
        && event.shiftKey
        && !event.repeat
        && !event.ctrlKey
        && !event.metaKey
        && !event.altKey
      ) {
        event.preventDefault();
        setInteractiveMode((current) => !current);
        return;
      }

      if (!matchesAltShiftShortcut(event, "h")) return;
      event.preventDefault();
      setIncludeToolHistory((current) => !current);
    };

    window.addEventListener("keydown", handleBehaviorShortcut, true);
    return () => {
      window.removeEventListener("keydown", handleBehaviorShortcut, true);
    };
  }, [isSubAgentRoute]);

  useEffect(() => {
    const handleWorkspaceExplorerShortcut = (event: KeyboardEvent) => {
      if (!matchesAltShiftShortcut(event, "e")) return;

      event.preventDefault();
      setFileTreeOpen((current) => !current);
    };

    window.addEventListener("keydown", handleWorkspaceExplorerShortcut, true);
    return () => {
      window.removeEventListener("keydown", handleWorkspaceExplorerShortcut, true);
    };
  }, [setFileTreeOpen]);

  useEffect(() => {
    const handleTodoShortcut = (event: KeyboardEvent) => {
      if (!matchesAltShiftShortcut(event, "t")) return;

      event.preventDefault();
      setSidePanel((current) => (current === "todo" ? null : "todo"));
    };

    window.addEventListener("keydown", handleTodoShortcut, true);
    return () => {
      window.removeEventListener("keydown", handleTodoShortcut, true);
    };
  }, []);

  useEffect(() => {
    const handleNewSessionShortcut = (event: KeyboardEvent) => {
      if (
        event.key.toLowerCase() !== "o"
        || !event.ctrlKey
        || !event.shiftKey
        || event.repeat
        || event.metaKey
        || event.altKey
      ) {
        return;
      }

      event.preventDefault();
      void navigate("/sessions");
    };

    window.addEventListener("keydown", handleNewSessionShortcut, true);
    return () => {
      window.removeEventListener("keydown", handleNewSessionShortcut, true);
    };
  }, [navigate]);

  // Hydrate saved session items when session detail data arrives.
  // Skip hydration when a live session is already attached and has
  // items — even if the event stream is reconnecting. Re-hydrating
  // during reconnection can briefly replace live items before replay
  // catches up, producing duplicates and flickering.
  useEffect(() => {
    if (!routeSessionId || !sessionDetailQuery.isSuccess) return;
    const sessionKey = getSavedSessionKey(routeSessionId);
    const existing = useSessionStore.getState().sessionsByKey[sessionKey];
    const hasServerLiveSource = Boolean(
      sessionDetailQuery.data.active_live_session
      || sessionDetailQuery.data.active_run
      || sessionDetailQuery.data.timeline,
    );
    const skipHydration =
      hasServerLiveSource
      && existing?.liveSessionId
      && !existing.sessionEnded
      && existing.items.length > 0;
    if (!skipHydration) {
      const serverSeq =
        sessionDetailQuery.data.active_live_session?.last_event_seq;
      hydrateSavedSession(
        routeSessionId,
        sessionDetailQuery.data.history_items.map(mapHistoryItem),
        typeof serverSeq === "number" ? serverSeq : undefined,
      );
    }
    const snapshotSession =
      sessionDetailQuery.data.active_live_session
      ?? sessionDetailQuery.data.active_run
      ?? timelineSessionFromDetail(sessionDetailQuery.data);
    if (snapshotSession) {
      const timeline = sessionDetailQuery.data.timeline;
      if (timeline) {
        const hasActiveTimelineSource = Boolean(
          sessionDetailQuery.data.active_live_session
          || sessionDetailQuery.data.active_run,
        );
        const displayTimeline = timelineForDisplay(sessionDetailQuery.data, timeline);
        hydrateLiveSnapshot(
          sessionKey,
          snapshotSession,
          hasActiveTimelineSource
            ? displayTimeline
            : { ...displayTimeline, session_ended: true },
        );
      } else {
        attachLiveSession(sessionKey, snapshotSession, {
          preserveItems: true,
        });
      }
    }
  }, [
    attachLiveSession,
    hydrateLiveSnapshot,
    hydrateSavedSession,
    routeSessionId,
    sessionDetailQuery.isSuccess,
    sessionDetailQuery.data,
  ]);

  const composerInputEnabled = !isSubAgentRoute && Boolean(
    (!routeSessionId && !sessionState)
    || (routeSessionId && !sessionState?.liveSessionId && !sessionState?.pendingUserQuestions)
    || (sessionState?.inputEnabled && !sessionState.pendingUserQuestions),
  );
  const composerCanStartRun = Boolean(!routeSessionId || (routeSessionId && !sessionState?.liveSessionId));
  const rawConnection = sessionState?.connection ?? "disconnected";
  const topbarConnection = composerInputEnabled && (rawConnection === "disconnected" || rawConnection === "connecting")
    ? "ready"
    : rawConnection;
  const recoveryNotice = rawConnection === "reconnecting"
    ? "Connection lost. Reconnecting to the live stream..."
    : rawConnection === "recovering"
      ? "Recovering the session from the latest snapshot..."
      : null;
  const recoveryFailed = rawConnection === "recovery_failed"
    ? "Unable to recover the live stream. Refresh the session to reload the latest snapshot."
    : null;

  useEffect(() => {
    if (composerInputEnabled && !sessionState?.sessionEnded) {
      composerRef.current?.focus();
    }
  }, [composerInputEnabled, sessionState?.sessionEnded]);

  useEffect(() => {
    if (inputWarnings.length === 0) return undefined;
    const timeoutId = window.setTimeout(() => setInputWarnings([]), 5000);
    return () => window.clearTimeout(timeoutId);
  }, [inputWarnings]);

  useEffect(() => {
    const sessionId = sessionState?.sessionId;
    if (!sessionId) return;
    void client.invalidateQueries({ queryKey: ["sessions"] });
    void client.invalidateQueries({ queryKey: ["session", sessionId] });
  }, [sessionState?.sessionId, client]);

  useSessionEvents(
    selectedRouteSessionKey,
    routeSessionId ?? null,
    sessionState?.liveSessionId ?? null,
  );

  useEffect(() => {
    const liveSessionId = sessionState?.liveSessionId;
    if (!liveSessionId || !sessionState?.sessionEnded) return;
    if (refreshedEndedLiveSessionsRef.current.has(liveSessionId)) return;
    refreshedEndedLiveSessionsRef.current.add(liveSessionId);
    if (fileTreeOpen) {
      void refreshWorkspaceFileTree()
        .then((payload) => {
          client.setQueryData(workspaceFileTreeKey, payload);
        })
        .catch(() => {
          void client.invalidateQueries({ queryKey: workspaceFileTreeKey });
        });
      return;
    }
    void client.invalidateQueries({ queryKey: workspaceFileTreeKey });
  }, [
    client,
    fileTreeOpen,
    sessionState?.liveSessionId,
    sessionState?.sessionEnded,
    workspaceFileTreeKey,
  ]);

  const loadedSessionRecord = useMemo(() => {
    if (!routeSessionId) return null;
    return (
      sessionDetailQuery.data?.session
      ?? sessionsQuery.data?.find((session) => session.session_id === routeSessionId)
      ?? null
    );
  }, [routeSessionId, sessionDetailQuery.data?.session, sessionsQuery.data]);

  const activeSessionRecord = useMemo(() => {
    if (!routeSessionId) return null;
    return (
      loadedSessionRecord
      ?? {
        session_id: routeSessionId,
        directory: workspaceRoot ?? "",
        provider: "",
        provider_id: null,
        model: "",
        profile_id: null,
        previous_id: null,
        title: "",
        total_tokens: 0,
        input_tokens: 0,
        output_tokens: 0,
        cost_usd: 0,
        created_at: "",
        updated_at: "",
      }
    );
  }, [routeSessionId, loadedSessionRecord, workspaceRoot]);

  const modelProfiles = configQuery.data?.model_profiles ?? [];
  const routeProfileId = routeSessionId ? activeSessionRecord?.profile_id ?? "" : "";
  const runtimeProfileId = sessionState?.runtime?.profile_id ?? "";
  const initialBlankProfileId = configQuery.data?.active_profile_id ?? modelProfiles[0]?.id ?? "";
  const selectedProfileId =
    pendingProfileId ?? (runtimeProfileId || (routeSessionId ? routeProfileId : initialBlankProfileId));
  const selectedSavedProfileId = resolveSavedProfileId(selectedProfileId, modelProfiles);
  const providerSupportsImages =
    sessionState?.runtime?.provider
      ? (
          configQuery.data?.options.provider_metadata[sessionState.runtime.provider]?.supports_image_inputs
          ?? supportsImageInputs
        )
      : supportsImageInputs;
  const localSttStatus = useLocalSttStatus(
    configQuery.data?.stt_provider_id === LOCAL_STT_PROVIDER_ID,
  );
  const dictationAvailability = useMemo(() => {
    const config = configQuery.data;
    if (!config) {
      return {
        available: false,
        reason: "Speech settings are still loading.",
      };
    }

    const sttProviderId = config.stt_provider_id;
    if (!sttProviderId) {
      return {
        available: false,
        reason: "Choose a speech-to-text provider in Settings to use dictation.",
      };
    }

    if (sttProviderId === LOCAL_STT_PROVIDER_ID) {
      if (localSttStatus?.state === "ready") {
        return { available: true, reason: null };
      }
      return {
        available: false,
        reason: localSttUnavailableReason(localSttStatus),
      };
    }

    const provider = config.providers.find((item) => item.id === sttProviderId);
    if (!provider) {
      return {
        available: false,
        reason: "The selected speech-to-text provider is unavailable. Choose a provider in Settings.",
      };
    }

    if (!provider.supports_stt) {
      return {
        available: false,
        reason: `${provider.name} does not support speech-to-text. Choose another provider in Settings.`,
      };
    }

    if (!providerHasCredentials(provider)) {
      return {
        available: false,
        reason: `Add credentials for ${provider.name} in Settings to use dictation.`,
      };
    }

    return {
      available: true,
      reason: null,
    };
  }, [configQuery.data, localSttStatus]);
  const profileSelectorDisabled =
    isSubAgentRoute
    || modelProfiles.length === 0
    || Boolean(sessionState && !composerInputEnabled)
    || createSessionMutation.isPending
    || setSessionProfileMutation.isPending
    || setActiveProfileMutation.isPending;

  const ensureDraftSession = async (): Promise<string> => {
    const existingSessionId = routeSessionId ?? sessionState?.sessionId;
    if (existingSessionId) return existingSessionId;
    const created = await createSessionMutation.mutateAsync({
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
        await createSessionMutation.mutateAsync({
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

  const handleTranscribeDictation = useCallback(async (file: File) => {
    const result = await transcribeSttAudio(file);
    return result.text;
  }, []);

  const handleEnhancePrompt = useCallback(async (text: string) => {
    const result = await enhancePromptMutation.mutateAsync({
      text,
      session_id: routeSessionId ?? sessionState?.sessionId ?? null,
    });
    return result.text;
  }, [enhancePromptMutation, routeSessionId, sessionState?.sessionId]);

  const handleProfileChange = async (nextProfileId: string) => {
    setPendingProfileId(nextProfileId);
    try {
      const sessionId = routeSessionId ?? sessionState?.sessionId ?? null;
      if (sessionId) {
        await setSessionProfileMutation.mutateAsync({
          sessionId,
          profileId: nextProfileId,
        });
        return;
      }
      const nextConfigRevision = configQuery.data?.config_revision;
      if (!nextConfigRevision) {
        throw new Error("Settings are not loaded yet.");
      }
      await setActiveProfileMutation.mutateAsync({
        profileId: nextProfileId,
        configRevision: nextConfigRevision,
      });
    } finally {
      setPendingProfileId(null);
    }
  };

  const handleNewSession = () => {
    void navigate("/sessions");
  };

  const handleForkMessage = useCallback((messageId: string) => {
    if (!routeSessionId || isSubAgentRoute) return;
    forkSessionMutation.reset();
    forkSessionMutation.mutate({ sessionId: routeSessionId, messageId });
  }, [forkSessionMutation, isSubAgentRoute, routeSessionId]);

  const canInterruptActiveTurn = Boolean(
    !isSubAgentRoute
    && sessionState?.liveSessionId
    && !sessionState.sessionEnded
    && !sessionState.inputEnabled,
  );
  const sessionDetailError = routeSessionId ? sessionDetailQuery.error : null;
  const sessionNotFound =
    sessionDetailError instanceof ApiError && sessionDetailError.status === 404;
  const sessionDetailLoadError =
    routeSessionId && sessionDetailError && !sessionNotFound
      ? "Unable to load this session right now."
      : null;
  const selectedSubAgent = isSubAgentRoute && routeSubAgentId
    ? sessionState?.subAgents[routeSubAgentId] ?? null
    : null;
  const selectedSubAgentIsRunning = selectedSubAgent?.status === "running";
  const rawTimelineItems = sessionState?.items ?? EMPTY_TIMELINE_ITEMS;
  const {
    items: displayedItems,
    itemsVersion: displayedItemsVersion,
  } = useTimelineDisplayProjection(
    rawTimelineItems,
    isSubAgentRoute ? routeSubAgentId ?? null : null,
  );
  const subAgentItems = useSubAgentItemMap(rawTimelineItems);
  const composerInputHistory = useMemo(
    () => {
      const history: string[] = [];
      for (const item of displayedItems) {
        if (
          item.kind === "message"
          && item.role === "user"
          && !item.subAgentId
          && item.content.trim().length > 0
        ) {
          history.push(item.content);
        }
      }
      return history;
    },
    [displayedItems],
  );
  const displayedSubAgents = useSubAgentDisplayMap(
    sessionState?.subAgents ?? {},
    isSubAgentRoute ? routeSubAgentId ?? null : null,
  );
  const latestDisplayedItem = displayedItems.at(-1);
  const selectedSubAgentHasFinalResponse =
    latestDisplayedItem?.kind === "message" && latestDisplayedItem.role === "assistant";
  const showSelectedSubAgentProcessing =
    selectedSubAgentIsRunning && !selectedSubAgentHasFinalResponse;
  const displayedProcessing: ProcessingState | null = isSubAgentRoute
    ? showSelectedSubAgentProcessing
      ? selectedSubAgent?.processing ?? null
      : null
    : sessionState?.processing ?? null;
  const composerIsProcessing = Boolean(
    displayedProcessing?.active
    || directSubmitPending
    || sendInputMutation.isPending
    || shellCommandMutation.isPending
    || (canInterruptActiveTurn && !sessionState?.pendingUserQuestions),
  );
  const canQueueComposerFollowUp = Boolean(
    !isSubAgentRoute
    && sessionState?.liveSessionId
    && !sessionState.sessionEnded
    && !sessionState.inputEnabled
    && !sessionState.pendingUserQuestions
    && displayedProcessing?.active,
  );
  const displayedWaitMessage = isSubAgentRoute
    ? showSelectedSubAgentProcessing
      ? selectedSubAgent?.waitMessage ?? null
      : null
    : sessionState?.waitMessage ?? null;
  const displayedTurnElapsedSeconds = isSubAgentRoute
    ? selectedSubAgent?.turnUsage?.elapsedSeconds ?? null
    : sessionState?.turnUsage?.elapsedSeconds ?? null;
  const displayedTurnCostUsd = isSubAgentRoute
    ? selectedSubAgent?.turnUsage?.usage?.estimated_cost_usd ?? null
    : sessionState?.turnUsage?.usage?.estimated_cost_usd ?? null;
  const displayedUsage = isSubAgentRoute
    ? selectedSubAgent?.sessionUsage ?? selectedSubAgent?.turnUsage?.usage ?? null
    : sessionState?.sessionUsage ?? sessionState?.turnUsage?.usage ?? null;

  // Nothing is shown until the session record has loaded, so "Untitled
  // session" does not flash first. The transition key is only set once a real
  // title exists: a later title change (the generated title replacing the
  // first-message placeholder) fades in, the first title does not.
  const subAgentTitle = isSubAgentRoute ? selectedSubAgent?.title ?? null : null;
  const topbarSessionTitle = loadedSessionRecord
    ? [loadedSessionRecord.title || "Untitled session", subAgentTitle]
        .filter(Boolean)
        .join(" › ")
    : null;
  const topbarTitleTransitionKey = loadedSessionRecord?.title
    ? [loadedSessionRecord.session_id, routeSubAgentId].filter(Boolean).join("/")
    : undefined;

  const tree = workspaceFileTreeSummaryQuery.isError ? undefined : workspaceFileTreeSummaryQuery.data;
  const branchIndicator = tree?.git_repository && (tree.git_branch || tree.git_detached_head) ? (
    <BranchIndicator branch={tree.git_branch} detachedHead={tree.git_detached_head} />
  ) : null;
  const headerBranch = branchIndicator && (
    <div className={cn("min-w-0 max-w-40", isSubAgentRoute ? "flex" : "hidden @5xl/chat:flex")}>
      {branchIndicator}
    </div>
  );
  const sessionPanel = (
    <div className="@container/chat flex min-h-0 flex-1 flex-col overflow-hidden bg-background">
      {statusOpen ? (
        <SessionStatusDialog
          key={routeSessionId ?? "draft"}
          sessionId={routeSessionId ?? sessionState?.sessionId ?? null}
          usage={sessionState?.sessionUsage ?? null}
          compactThreshold={sessionState?.runtime?.compact_threshold ?? null}
          onClose={() => setStatusOpen(false)}
        />
      ) : null}
      <div
        data-session-topbar=""
        className="@container flex h-12 min-h-12 shrink-0 items-center justify-between gap-3 border-b bg-sidebar px-4"
      >
        <div
          className={cn(
            "flex min-w-0 items-center gap-2",
            !isSidebarOpen && "@xl:min-w-fit @xl:flex-1",
          )}
        >
          <ConnectionBadge connection={topbarConnection} />
          <ProfileSelector
            selectedProfileId={selectedProfileId}
            modelProfiles={modelProfiles}
            isLoading={configQuery.isPending}
            disabled={profileSelectorDisabled}
            onChange={(id) => {
              void handleProfileChange(id);
            }}
          />
        </div>
        {!isSidebarOpen ? (
          <div
            data-session-topbar-workspace=""
            className="hidden min-w-0 items-center justify-center gap-1.5 overflow-hidden @xl:flex"
          >
            <div
              className={cn(
                "min-w-0 items-center",
                topbarSessionTitle ? "hidden max-w-48 shrink-0 @3xl:flex" : "flex",
              )}
              aria-label="Current workspace"
            >
              <WorkspaceBadge variant="text" tooltipSide="bottom" />
            </div>
            {headerBranch}
            {topbarSessionTitle ? (
              <>
                <ChevronRightIcon
                  className="hidden size-3.5 shrink-0 text-muted-foreground @3xl:block"
                  aria-hidden="true"
                />
                <TruncatedText
                  data-session-topbar-title=""
                  transitionKey={topbarTitleTransitionKey}
                  className="text-sm text-foreground"
                >
                  {topbarSessionTitle}
                </TruncatedText>
              </>
            ) : null}
          </div>
        ) : headerBranch}
        <div
          className={cn(
            "flex shrink-0 items-center justify-end gap-2",
            !isSidebarOpen && "@xl:flex-1",
          )}
        >
          {!isSubAgentRoute ? (
            <>
              <div
                data-topbar-group=""
                className="flex items-center gap-1"
                role="group"
                aria-label="Agent behavior"
              >
                <Tooltip>
                  <TooltipTrigger asChild>
                    <Toggle
                      type="button"
                      variant="default"
                      size="default"
                      data-topbar-control="interactive"
                      pressed={interactiveMode}
                      aria-label={
                        interactiveMode ? "Disable interactive mode" : "Enable interactive mode"
                      }
                      aria-keyshortcuts="Shift+Tab"
                      onPressedChange={setInteractiveMode}
                    >
                      <LayoutDashboardIcon aria-hidden="true" />
                    </Toggle>
                  </TooltipTrigger>
                  <TooltipContent side="bottom" align="end">
                    {interactiveMode
                      ? "Interactive mode on. The agent can create forms, charts and tables tailored to your conversation. Shift+Tab to disable."
                      : "Interactive mode off. Let the agent create forms, charts and tables tailored to your conversation. Shift+Tab to enable."}
                  </TooltipContent>
                </Tooltip>
                <Tooltip>
                  <TooltipTrigger asChild>
                    <Toggle
                      type="button"
                      variant="default"
                      size="default"
                      data-topbar-control="tool-history"
                      pressed={includeToolHistory}
                      aria-label={
                        includeToolHistory
                          ? "Disable tool history"
                          : "Enable tool history"
                      }
                      aria-keyshortcuts={TOOL_HISTORY_SHORTCUT}
                      onPressedChange={setIncludeToolHistory}
                    >
                      <HistoryIcon aria-hidden="true" />
                    </Toggle>
                  </TooltipTrigger>
                  <TooltipContent side="bottom" align="end">
                    {includeToolHistory
                      ? `Tool history on. Prior tool calls and results are included. ${toolHistoryShortcutLabel} to disable.`
                      : `Tool history off. Include prior tool calls and results. ${toolHistoryShortcutLabel} to enable.`}
                  </TooltipContent>
                </Tooltip>
              </div>
              <Separator
                orientation="vertical"
                decorative
              />
            </>
          ) : null}
          <div
            data-topbar-group=""
                className="flex items-center gap-1"
            role="group"
            aria-label="Workspace views"
          >
            <Tooltip>
              <TooltipTrigger asChild>
                <Toggle
                  type="button"
                  variant="default"
                  size="default"
                  data-topbar-control="file-tree"
                  className="relative"
                  pressed={fileTreeOpen}
                  aria-label={
                    fileTreeOpen
                      ? "Close workspace explorer"
                      : "Open workspace explorer"
                  }
                  aria-keyshortcuts={WORKSPACE_EXPLORER_SHORTCUT}
                  aria-expanded={fileTreeOpen}
                  aria-controls="workspace-file-tree-panel"
                  onPressedChange={setFileTreeOpen}
                >
                  <PanelRightIcon aria-hidden="true" />
                  {showWorkspaceFileTreeChangeDot ? (
                    <span
                      aria-hidden="true"
                      data-change-dot=""
                      className={CHANGE_DOT_CLASS}
                    />
                  ) : null}
                </Toggle>
              </TooltipTrigger>
              <TooltipContent side="bottom" align="end">
                {workspaceExplorerTooltip}
              </TooltipContent>
            </Tooltip>
            {todoFilePaths.length > 0 ? (
              <Tooltip>
                <TooltipTrigger asChild>
                  <Toggle
                    type="button"
                    variant="default"
                    size="default"
                    data-topbar-control="todo"
                    className="relative"
                    pressed={todoPanelOpen}
                    aria-label={todoPanelOpen ? "Close Todo" : "Open Todo"}
                    aria-keyshortcuts={TODO_SHORTCUT}
                    aria-expanded={todoPanelOpen}
                    aria-controls="todo-panel"
                    onPressedChange={(pressed) =>
                      setSidePanel(pressed ? "todo" : null)}
                  >
                    <ListChecksIcon aria-hidden="true" />
                    {showTodoChangeDot ? (
                      <span aria-hidden="true" data-change-dot="" className={CHANGE_DOT_CLASS} />
                    ) : null}
                  </Toggle>
                </TooltipTrigger>
                <TooltipContent side="bottom" align="end">
                  {`Todo${todoFilePaths.length > 1 ? ` (${todoFilePaths.length} files)` : ""}. `
                    + `${todoShortcutLabel} to ${todoPanelOpen ? "close" : "open"}.`}
                </TooltipContent>
              </Tooltip>
            ) : null}
            {!isSubAgentRoute ? (
              <Tooltip>
                <TooltipTrigger asChild>
                  <Toggle
                    type="button"
                    variant="default"
                    size="default"
                    data-topbar-control="background-tasks"
                    className="relative"
                    pressed={backgroundPanelOpen}
                    aria-label={
                      backgroundPanelOpen
                        ? "Close background tasks"
                        : "Open background tasks"
                    }
                    aria-expanded={backgroundPanelOpen}
                    aria-controls="background-tasks-panel"
                    onPressedChange={(pressed) =>
                      setSidePanel(pressed ? "background" : null)}
                  >
                    <LayersIcon aria-hidden="true" />
                    {runningBackgroundTaskCount > 0 && !backgroundPanelOpen ? (
                      <span
                        aria-hidden="true"
                        data-change-dot=""
                        className={CHANGE_DOT_CLASS}
                      />
                    ) : null}
                  </Toggle>
                </TooltipTrigger>
                <TooltipContent side="bottom" align="end">
                  {runningBackgroundTaskCount > 0
                    ? `Background tasks: ${runningBackgroundTaskCount} running`
                    : "Background tasks"}
                </TooltipContent>
              </Tooltip>
            ) : null}
            <Tooltip>
              <TooltipTrigger asChild>
                <Toggle
                  type="button"
                  variant="default"
                  size="default"
                  data-topbar-control="terminal"
                  pressed={terminalPanelOpen}
                  aria-label={terminalPanelOpen ? "Close terminal" : "Open terminal"}
                  aria-expanded={terminalPanelOpen}
                  aria-controls="terminal-panel"
                  onPressedChange={(pressed) =>
                    setSidePanel(pressed ? "terminal" : null)}
                >
                  <SquareTerminalIcon aria-hidden="true" />
                </Toggle>
              </TooltipTrigger>
              <TooltipContent side="bottom" align="end">
                Terminal
              </TooltipContent>
            </Tooltip>
          </div>
          {routeSessionId && !isSubAgentRoute ? (
            <RunHistory
              sessionId={routeSessionId}
              compactThreshold={sessionState?.runtime?.compact_threshold ?? null}
              usage={displayedUsage}
            />
          ) : (
            <UsageBar
              compactThreshold={sessionState?.runtime?.compact_threshold ?? null}
              usage={displayedUsage}
            />
          )}
        </div>
      </div>

      <div className="flex shrink-0 flex-col gap-2 px-5 empty:hidden">
        {inputWarnings.length > 0 ? (
          <Alert>
            <AlertTriangleIcon />
            <AlertDescription>{inputWarnings.join(" ")}</AlertDescription>
          </Alert>
        ) : null}
        {recoveryNotice ? (
          <Alert>
            <AlertTriangleIcon />
            <AlertDescription>{recoveryNotice}</AlertDescription>
          </Alert>
        ) : null}
        {recoveryFailed ? (
          <Alert variant="destructive">
            <AlertTriangleIcon />
            <AlertDescription>{recoveryFailed}</AlertDescription>
          </Alert>
        ) : null}
        {sessionState?.fatalError ? (
          <Alert variant="destructive">
            <AlertTriangleIcon />
            <AlertDescription>{sessionState.fatalError}</AlertDescription>
          </Alert>
        ) : null}
        {createSessionMutation.error ? (
          <Alert variant="destructive">
            <AlertTriangleIcon />
            <AlertDescription>{createSessionMutation.error.message}</AlertDescription>
          </Alert>
        ) : null}
        {setSessionProfileMutation.error ? (
          <Alert variant="destructive">
            <AlertTriangleIcon />
            <AlertDescription>{setSessionProfileMutation.error.message}</AlertDescription>
          </Alert>
        ) : null}
        {forkSessionMutation.error ? (
          <Alert variant="destructive">
            <AlertTriangleIcon />
            <AlertDescription>{forkSessionMutation.error.message}</AlertDescription>
          </Alert>
        ) : null}
        {setActiveProfileMutation.error ? (
          <Alert variant="destructive">
            <AlertTriangleIcon />
            <AlertDescription>{setActiveProfileMutation.error.message}</AlertDescription>
          </Alert>
        ) : null}
        {!isSubAgentRoute && interruptMutation.error ? (
          <Alert variant="destructive">
            <AlertTriangleIcon />
            <AlertDescription>{interruptMutation.error.message}</AlertDescription>
          </Alert>
        ) : null}
        {interruptShellToolMutation.error ? (
          <Alert variant="destructive">
            <AlertTriangleIcon />
            <AlertDescription>
              {interruptShellToolMutation.error.message}
            </AlertDescription>
          </Alert>
        ) : null}
        {!isSubAgentRoute && sendQueuedFollowUpMutation.error ? (
          <Alert variant="destructive">
            <AlertTriangleIcon />
            <AlertDescription>{sendQueuedFollowUpMutation.error.message}</AlertDescription>
          </Alert>
        ) : null}
        {!isSubAgentRoute && cancelQueuedFollowUpMutation.error ? (
          <Alert variant="destructive">
            <AlertTriangleIcon />
            <AlertDescription>{cancelQueuedFollowUpMutation.error.message}</AlertDescription>
          </Alert>
        ) : null}
        {sessionDetailLoadError ? (
          <Alert variant="destructive">
            <AlertTriangleIcon />
            <AlertDescription>{sessionDetailLoadError}</AlertDescription>
          </Alert>
        ) : null}
      </div>

      {sessionNotFound ? (
        <EmptyState
          title="Session not found"
          description={
            sessionDetailError instanceof Error
              ? sessionDetailError.message
              : "This session does not exist in the current workspace."
          }
          action={
            <Button type="button" onClick={handleNewSession}>
              Start new session
            </Button>
          }
        />
      ) : (
        <>
          {!isSubAgentRoute ? (
            <ReplySelectionPopover
              ref={replyRef}
              onAddReply={(quote, comment) => composerRef.current?.addReplySnippet(quote, comment)}
            />
          ) : null}
          <WorkspaceRootContext.Provider value={workspaceRoot ?? null}>
            <SessionActionsContext.Provider value={composerInputEnabled && !sessionState?.sessionEnded ? sessionActions : null}>
              <OpenWorkspaceFileLinkContext.Provider value={openWorkspaceFileLink}>
                <SessionTimeline
                  key={JSON.stringify([selectedRouteSessionKey, routeSubAgentId])}
                  newSession={!routeSessionId && composerInputEnabled}
                  items={displayedItems}
                  itemsVersion={displayedItemsVersion}
                  subAgents={displayedSubAgents}
                  subAgentItems={subAgentItems}
                  turnElapsedSeconds={displayedTurnElapsedSeconds}
                  turnCostUsd={displayedTurnCostUsd}
                  connection={sessionState?.connection ?? "disconnected"}
                  waitMessage={displayedWaitMessage}
                  processing={displayedProcessing}
                  parentSessionId={routeSessionId ?? sessionState?.sessionId ?? undefined}
                  showSubAgentCards={!isSubAgentRoute}
                  onForkMessage={!isSubAgentRoute ? handleForkMessage : undefined}
                  interruptingShellCallId={
                    interruptShellToolMutation.isPending
                      ? interruptShellToolMutation.variables
                      : null
                  }
                  onInterruptShellTool={
                    requestShellToolInterrupt
                  }
                />
              </OpenWorkspaceFileLinkContext.Provider>
            </SessionActionsContext.Provider>
          </WorkspaceRootContext.Provider>
          {!isSubAgentRoute && sessionState?.pendingUserQuestions?.form ? (
            <InteractionFormPanel
              key={sessionState.pendingUserQuestions.prompt_id}
              form={sessionState.pendingUserQuestions.form}
              isSubmitting={questionResponseMutation.isPending}
              errorMessage={questionResponseMutation.error?.message}
              onRespond={(response) => questionResponseMutation.mutate(response)}
            />
          ) : !isSubAgentRoute && sessionState?.pendingUserQuestions ? (
            <UserQuestionsPanel
              prompt={sessionState.pendingUserQuestions}
              isSubmitting={questionResponseMutation.isPending}
              errorMessage={questionResponseMutation.error?.message ?? null}
              onSubmit={async (answers) => {
                await questionResponseMutation.mutateAsync(answers);
              }}
            />
          ) : null}
          {isSubAgentRoute && routeSessionId ? (
            <div className="mt-4 flex justify-center px-3 pt-4 pb-5">
              <Button
                type="button"
                variant="outline"
                asChild
              >
                <Link to={`/sessions/${encodeURIComponent(routeSessionId)}`}>
                  <ArrowLeftIcon data-icon="inline-start" aria-hidden="true" />
                  Back to main session
                </Link>
              </Button>
            </div>
          ) : (
            <>
            {/* Reserve the compact changes row during a run, before the first edit arrives. */}
            <div className={composerIsProcessing && !fileTreeOpen ? "min-h-6 shrink-0" : undefined}>
              {tree && !fileTreeOpen && (
                <WorkspaceChanges files={changedFiles} onReview={path => setSidePanel({
                  path, lines: null, workspaceKey: workspaceQueryKey, mode: "diff",
                })} />
              )}
            </div>
            <Composer
              ref={composerRef}
              branchIndicator={branchIndicator}
              inputEnabled={composerInputEnabled}
              sessionEnded={sessionState?.sessionEnded ?? false}
              liveSessionId={sessionState?.liveSessionId ?? null}
              workspaceKey={workspaceQueryKey}
              workspaceFileIndexGeneration={
                workspaceFileTreeSummaryQuery.data?.index_generation ?? null
              }
              workspaceFileIndexRevision={
                workspaceFileTreeSummaryQuery.data?.index_revision ?? null
              }
              inputHistory={composerInputHistory}
              canCreateSession={composerCanStartRun}
              supportsImageInputs={providerSupportsImages}
              interactiveMode={interactiveMode}
            isSubmitting={
              directSubmitPending
              || sendInputMutation.isPending
              || shellCommandMutation.isPending
              || sendQueuedFollowUpMutation.isPending
              || cancelQueuedFollowUpMutation.isPending
            }
              isProcessing={composerIsProcessing}
              canQueueFollowUp={canQueueComposerFollowUp}
        queuedFollowUps={sessionState?.queuedFollowUps ?? []}
              onSubmit={handleSubmit}
            onSendQueuedFollowUp={async (id) => {
              await sendQueuedFollowUpMutation.mutateAsync(id);
            }}
            onCancelQueuedFollowUp={async (id) => {
              await cancelQueuedFollowUpMutation.mutateAsync(id);
            }}
            isSendingQueuedFollowUp={
              sendQueuedFollowUpMutation.isPending || cancelQueuedFollowUpMutation.isPending
            }
              canInterrupt={canInterruptActiveTurn}
              isInterrupting={interruptMutation.isPending}
              dictationAvailable={dictationAvailability.available}
              dictationUnavailableReason={dictationAvailability.reason}
              onTranscribeDictation={handleTranscribeDictation}
              onEnhancePrompt={handleEnhancePrompt}
              restoredInput={sessionState?.restoredInput ?? null}
              onRestoredInputConsumed={() => {
                if (selectedRouteSessionKey) {
                  consumeRestoredInput(selectedRouteSessionKey);
                }
              }}
              onInterrupt={() => {
                interruptMutation.mutate();
              }}
            />
            </>
          )}
        </>
      )}
    </div>
  );

  const sidePanelVisible =
    sidePanel !== null
    && (fileTreeOpen || terminalPanelOpen || todoPanelOpen || !isSubAgentRoute);
  const visiblePanel = sidePanelVisible ? sidePanel : null;
  const sidePanelExpansion = useExpandableSidePanel(visiblePanel);
  const { renderedPanel, elementRef } = useSidePanelTransition(visiblePanel);
  const fileReveal = typeof renderedPanel === "object" ? renderedPanel : null;

  return (
    <AppSidebarLayout>
      <section
        data-session-panel-wrapper=""
        className="flex h-full min-h-0 flex-col overflow-hidden"
        data-debug-session-key={selectedRouteSessionKey ?? undefined}
        data-debug-session-id={sessionState?.sessionId ?? undefined}
        data-debug-live-session-id={sessionState?.liveSessionId ?? undefined}
        data-debug-event-cursor={sessionState?.lastEventSeq ?? undefined}
        data-debug-connection={sessionState?.connection ?? undefined}
      >
        {/* The chat always lives in the same panel so opening or closing a
            side panel never remounts it (which would drop composer state). */}
        <ResizablePanelGroup
          direction="horizontal"
          data-session-split={sidePanelVisible ? "open" : "closed"}
          className="min-h-0 flex-1 overflow-hidden"
        >
          <ResizablePanel
            id="session-main"
            // Panel styles its inner wrapper; keep the chat growing to full height.
            className="flex min-h-0 flex-col"
            defaultSize="50%"
            minSize="30%"
          >
            {sessionPanel}
          </ResizablePanel>
          {renderedPanel !== null ? (
            <>
            <ResizableHandle withHandle disabled={!sidePanelVisible} />
            <ResizablePanel
              id="session-files"
              elementRef={elementRef}
              inert={!sidePanelVisible}
              panelRef={sidePanelExpansion.panelRef}
              defaultSize="50%"
              minSize="25%"
            >
              {isFilesSidePanel(renderedPanel) ? (
                <WorkspaceFileTreePanel
                  key={workspaceQueryKey}
                  workspaceKey={workspaceQueryKey}
                  fileReveal={fileReveal?.workspaceKey === workspaceQueryKey ? fileReveal : null}
                  onClose={() => setFileTreeOpen(false)}
                />
              ) : renderedPanel === "terminal" ? (
                <TerminalPanel onClose={() => setSidePanel(null)} />
              ) : renderedPanel === "todo" ? (
                <TodoPanel
                  paths={todoFilePaths}
                  workspaceKey={workspaceQueryKey}
                  onClose={() => setSidePanel(null)}
                />
              ) : (
                <BackgroundTasksPanel
                  sessionId={routeSessionId ?? sessionState?.sessionId ?? null}
                  tasks={sessionState?.backgroundTasks ?? []}
                  onKill={async (taskId) => {
                    await killBackgroundTaskMutation.mutateAsync(taskId);
                  }}
                  onClose={() => setSidePanel(null)}
                  expanded={sidePanelExpansion.expanded}
                  onToggleExpand={sidePanelExpansion.toggle}
                />
              )}
            </ResizablePanel>
            </>
          ) : null}
        </ResizablePanelGroup>
      </section>
    </AppSidebarLayout>
  );
}

function mapHistoryItem(item: HistoryItem): TimelineItem {
  return {
    kind: "message",
    itemId: item.item_id,
    createdAt: item.created_at,
    updatedAt: item.created_at,
    messageId: item.message_id,
    partIds: item.part_ids,
    role: item.role,
    content: item.content,
    filePaths: item.file_paths,
    imageAttachments: item.image_attachments,
    markdown: item.markdown,
  };
}

function historyItemToSnapshotItem(item: HistoryItem): Record<string, unknown> {
  return {
    kind: "message",
    itemId: item.item_id,
    message_id: item.message_id,
    part_ids: item.part_ids,
    role: item.role,
    content: item.content,
    file_paths: item.file_paths,
    image_attachments: item.image_attachments,
    markdown: item.markdown,
    created_at: item.created_at,
    updated_at: item.created_at,
  };
}

function messageSignature(item: Record<string, unknown>): string | null {
  if (item.kind !== "message") return null;
  const role = typeof item.role === "string" ? item.role : "";
  const content = typeof item.content === "string" ? item.content : "";
  const filePaths = Array.isArray(item.file_paths) ? item.file_paths : [];
  const imageAttachments = Array.isArray(item.image_attachments) ? item.image_attachments : [];
  return JSON.stringify([role, content, filePaths, imageAttachments]);
}

function snapshotTurnUsage(item: Record<string, unknown>): unknown {
  return item.turn_usage ?? item.turnUsage ?? null;
}

function copySnapshotTurnUsageToHistory(
  historyItems: Record<string, unknown>[],
  historyIndex: number,
  snapshotItem: Record<string, unknown>,
): void {
  const turnUsage = snapshotTurnUsage(snapshotItem);
  if (turnUsage === null || typeof turnUsage !== "object") return;
  historyItems[historyIndex] = {
    ...historyItems[historyIndex],
    turn_usage: turnUsage,
  };
}

function persistedMessageId(item: Record<string, unknown>): string | null {
  if (item.kind !== "message") return null;
  return typeof item.message_id === "string"
    ? item.message_id
    : typeof item.messageId === "string"
      ? item.messageId
      : null;
}

function snapshotItemId(item: Record<string, unknown>): string {
  return typeof item.itemId === "string"
    ? item.itemId
    : typeof item.item_id === "string"
      ? item.item_id
      : "";
}

function snapshotSubAgentId(item: Record<string, unknown>): string | null {
  return typeof item.sub_agent_id === "string"
    ? item.sub_agent_id
    : typeof item.subAgentId === "string"
      ? item.subAgentId
      : null;
}

function isHistoricalSnapshotMessage(item: Record<string, unknown>): boolean {
  return item.kind === "message"
    && !snapshotSubAgentId(item)
    && (item.historical === true || snapshotItemId(item).startsWith("history-"));
}

function timelineForDisplay(
  detail: SessionDetailPayload,
  timeline: LiveSessionSnapshot,
): LiveSessionSnapshot {
  const activeTimeline = Boolean(
    !timeline.session_ended && (detail.active_live_session || detail.active_run),
  );
  const dormantTimeline = !activeTimeline;
  if ((!activeTimeline && !dormantTimeline) || detail.history_items.length === 0) {
    return timeline;
  }

  const historyItems = detail.history_items.map(historyItemToSnapshotItem);
  const historySignatureCounts = new Map<string, number>();
  for (const item of historyItems) {
    const signature = messageSignature(item);
    if (signature) {
      historySignatureCounts.set(signature, (historySignatureCounts.get(signature) ?? 0) + 1);
    }
  }
  const snapshotSignatureCounts = new Map<string, number>();
  for (const item of timeline.items) {
    if (persistedMessageId(item) && !isHistoricalSnapshotMessage(item)) continue;
    const signature = messageSignature(item);
    if (signature) {
      snapshotSignatureCounts.set(signature, (snapshotSignatureCounts.get(signature) ?? 0) + 1);
    }
  }
  const historyMessageIds = new Set(
    historyItems.flatMap((item) => {
      const messageId = persistedMessageId(item);
      return messageId ? [messageId] : [];
    }),
  );
  const mergedItems: Record<string, unknown>[] = [];
  const pendingUnanchoredItems: Record<string, unknown>[] = [];
  let pendingHistoryBoundaryIndex: number | null = null;
  const consumedHistoryIndexes = new Set<number>();
  const appendHistoryRange = (endIndex: number, includeEnd: boolean) => {
    const upperBound = includeEnd ? endIndex : endIndex - 1;
    for (let index = 0; index <= upperBound; index += 1) {
      if (consumedHistoryIndexes.has(index)) continue;
      mergedItems.push(historyItems[index]);
      consumedHistoryIndexes.add(index);
    }
  };
  const appendRemainingHistory = () => {
    for (let index = 0; index < historyItems.length; index += 1) {
      if (consumedHistoryIndexes.has(index)) continue;
      mergedItems.push(historyItems[index]);
      consumedHistoryIndexes.add(index);
    }
  };
  const compactionMarkerIndex = historyItems.findIndex((historyItem) => (
    historyItem.role === "assistant"
    && typeof historyItem.content === "string"
    && historyItem.content.trim() === "[compacted context]"
  ));
  const hasCompactionMarkerBefore = (index: number): boolean => (
    compactionMarkerIndex >= 0 && compactionMarkerIndex < index
  );
  const createdAtTime = (item: Record<string, unknown>): number | null => {
    const createdAt = typeof item.created_at === "string" ? item.created_at : item.createdAt;
    if (typeof createdAt !== "string") return null;
    const time = Date.parse(createdAt);
    return Number.isNaN(time) ? null : time;
  };
  const firstUnconsumedHistoryIndex = (): number => {
    for (let index = 0; index < historyItems.length; index += 1) {
      if (consumedHistoryIndexes.has(index)) continue;
      return index;
    }
    return -1;
  };
  const firstUnconsumedHistoryTime = (): number | null => {
    const index = firstUnconsumedHistoryIndex();
    if (index < 0) {
      return null;
    }
    return createdAtTime(historyItems[index]);
  };
  const appendFirstUnconsumedHistory = (): boolean => {
    const index = firstUnconsumedHistoryIndex();
    if (index < 0) {
      return false;
    }
    appendHistoryRange(index, true);
    return true;
  };
  const isBeforeFirstUnconsumedHistory = (item: Record<string, unknown>): boolean => {
    const itemTime = createdAtTime(item);
    const historyTime = firstUnconsumedHistoryTime();
    return itemTime !== null && historyTime !== null && itemTime < historyTime;
  };
  const hasWorkBeforeNextMessage = (itemIndex: number): boolean => {
    for (let index = itemIndex + 1; index < timeline.items.length; index += 1) {
      const candidate = timeline.items[index];
      if (candidate.kind === "message") return false;
      return true;
    }
    return false;
  };
  const isPreCompactionStaleSnapshot = (
    item: Record<string, unknown>,
    itemIndex: number,
    historyIndex: number,
  ): boolean => {
    if (consumedHistoryIndexes.size > 0 || !isHistoricalSnapshotMessage(item)) return false;
    if (!hasCompactionMarkerBefore(historyIndex)) return false;
    const compactionMarker = historyItems[compactionMarkerIndex];
    const itemCreatedAt = createdAtTime(item);
    const compactionCreatedAt = compactionMarker ? createdAtTime(compactionMarker) : null;
    if (itemCreatedAt !== null && compactionCreatedAt !== null) {
      return itemCreatedAt < compactionCreatedAt;
    }
    return hasWorkBeforeNextMessage(itemIndex);
  };
  const matchingUniqueHistorySignatureIndex = (
    item: Record<string, unknown>,
    options?: { requireUniqueSnapshotSignature?: boolean },
  ): number => {
    const signature = messageSignature(item);
    if (!signature) return -1;
    if (historySignatureCounts.get(signature) !== 1) {
      return -1;
    }
    if (options?.requireUniqueSnapshotSignature !== false && snapshotSignatureCounts.get(signature) !== 1) {
      return -1;
    }
    return historyItems.findIndex((historyItem, candidateIndex) => (
      !consumedHistoryIndexes.has(candidateIndex)
      && messageSignature(historyItem) === signature
    ));
  };
  const preCompactionDuplicateHistoryIndex = (item: Record<string, unknown>, itemIndex: number): number => {
    if (!persistedMessageId(item)) return -1;
    const signatureIndex = matchingUniqueHistorySignatureIndex(
      item,
      { requireUniqueSnapshotSignature: false },
    );
    if (signatureIndex < 0) return -1;
    return isPreCompactionStaleSnapshot(item, itemIndex, signatureIndex) ? signatureIndex : -1;
  };
  const matchingHistoryIndex = (item: Record<string, unknown>, itemIndex: number): number => {
    const messageId = persistedMessageId(item);
    if (messageId) {
      const index = historyItems.findIndex((historyItem, candidateIndex) => (
        !consumedHistoryIndexes.has(candidateIndex)
        && persistedMessageId(historyItem) === messageId
      ));
      if (index >= 0) return index;
      if (activeTimeline && !isHistoricalSnapshotMessage(item)) return -1;
    } else if (activeTimeline && !isHistoricalSnapshotMessage(item)) {
      return -1;
    }
    const signatureIndex = matchingUniqueHistorySignatureIndex(item);
    if (messageId && signatureIndex >= 0 && isPreCompactionStaleSnapshot(item, itemIndex, signatureIndex)) {
      return -1;
    }
    return signatureIndex;
  };
  const skippedHistoryBoundaryIndex = (item: Record<string, unknown>): number => {
    const messageId = persistedMessageId(item);
    if (messageId) {
      const index = historyItems.findIndex((historyItem, candidateIndex) => (
        !consumedHistoryIndexes.has(candidateIndex)
        && persistedMessageId(historyItem) === messageId
      ));
      if (index >= 0) return index;
    }
    if (!isHistoricalSnapshotMessage(item)) return -1;
    const signature = messageSignature(item);
    if (!signature) return -1;
    return historyItems.findIndex((historyItem, candidateIndex) => (
      !consumedHistoryIndexes.has(candidateIndex)
      && messageSignature(historyItem) === signature
    ));
  };
  const rememberPendingHistoryBoundary = (item: Record<string, unknown>): boolean => {
    const boundaryIndex = skippedHistoryBoundaryIndex(item);
    if (boundaryIndex < 0) return false;
    if (consumedHistoryIndexes.size === 0) {
      pendingHistoryBoundaryIndex = pendingHistoryBoundaryIndex === null
        ? boundaryIndex
        : Math.min(pendingHistoryBoundaryIndex, boundaryIndex);
    }
    return true;
  };
  const flushPendingAtHistoryBoundary = (): boolean => {
    if (pendingHistoryBoundaryIndex === null || pendingUnanchoredItems.length === 0) {
      return false;
    }
    appendHistoryRange(pendingHistoryBoundaryIndex, true);
    mergedItems.push(...pendingUnanchoredItems);
    pendingUnanchoredItems.length = 0;
    pendingHistoryBoundaryIndex = null;
    return true;
  };

  for (let itemIndex = 0; itemIndex < timeline.items.length; itemIndex += 1) {
    const item = timeline.items[itemIndex];
    if (consumedHistoryIndexes.size === 0 && item.kind !== "message") {
      if (mergedItems.length > 0) {
        mergedItems.push(item);
        continue;
      }
      if (flushPendingAtHistoryBoundary()) {
        mergedItems.push(item);
        continue;
      }
      pendingUnanchoredItems.push(item);
      continue;
    }
    if (item.kind !== "message") {
      mergedItems.push(item);
      continue;
    }
    const historyIndex = matchingHistoryIndex(item, itemIndex);
    if (historyIndex >= 0) {
      copySnapshotTurnUsageToHistory(historyItems, historyIndex, item);
      appendHistoryRange(historyIndex, pendingUnanchoredItems.length === 0);
      mergedItems.push(...pendingUnanchoredItems);
      pendingUnanchoredItems.length = 0;
      pendingHistoryBoundaryIndex = null;
      appendHistoryRange(historyIndex, true);
      continue;
    }
    const messageId = persistedMessageId(item);
    if (messageId && historyMessageIds.has(messageId)) {
      rememberPendingHistoryBoundary(item);
      continue;
    }
    if (messageId && isHistoricalSnapshotMessage(item)) {
      const duplicateHistoryIndex = preCompactionDuplicateHistoryIndex(item, itemIndex);
      if (duplicateHistoryIndex >= 0) {
        consumedHistoryIndexes.add(duplicateHistoryIndex);
      }
      mergedItems.push(...pendingUnanchoredItems);
      pendingUnanchoredItems.length = 0;
      pendingHistoryBoundaryIndex = null;
      mergedItems.push(item);
      continue;
    }
    if (isHistoricalSnapshotMessage(item)) {
      const signature = messageSignature(item);
      if (signature && historySignatureCounts.has(signature)) {
        rememberPendingHistoryBoundary(item);
        continue;
      }
      if (rememberPendingHistoryBoundary(item)) {
        continue;
      }
      // Previous-run model output that was shown live may not have a
      // persisted message_id. Keep it when it does not match saved history.
      if (consumedHistoryIndexes.size === 0) {
        pendingUnanchoredItems.push(item);
        continue;
      }
      mergedItems.push(...pendingUnanchoredItems);
      pendingUnanchoredItems.length = 0;
      pendingHistoryBoundaryIndex = null;
      mergedItems.push(item);
      continue;
    }
    if (activeTimeline && consumedHistoryIndexes.size === 0) {
      if (isBeforeFirstUnconsumedHistory(item)) {
        appendFirstUnconsumedHistory();
        mergedItems.push(...pendingUnanchoredItems);
        pendingUnanchoredItems.length = 0;
        pendingHistoryBoundaryIndex = null;
        mergedItems.push(item);
        continue;
      }
      appendRemainingHistory();
      mergedItems.push(...pendingUnanchoredItems);
      pendingUnanchoredItems.length = 0;
      pendingHistoryBoundaryIndex = null;
      mergedItems.push(item);
      continue;
    }
    if (consumedHistoryIndexes.size === 0) {
      pendingUnanchoredItems.push(item);
      continue;
    }
    mergedItems.push(item);
  }
  flushPendingAtHistoryBoundary();
  appendRemainingHistory();
  mergedItems.push(...pendingUnanchoredItems);

  return {
    ...timeline,
    items: mergedItems,
  };
}

function timelineSessionFromDetail(detail: SessionDetailPayload): LiveSession | null {
  if (!detail.timeline) return null;
  const session = detail.session;
  return {
    live_session_id: detail.timeline.live_session_id,
    session_id: detail.timeline.session_id,
    task_id: session.task_id ?? null,
    kind: "session",
    project_dir: session.directory,
    provider_id: session.provider_id,
    profile_id: session.profile_id,
    provider: session.provider,
    model: session.model,
    reasoning_effort: detail.timeline.runtime?.reasoning_effort ?? "",
    compact_threshold: detail.timeline.runtime?.compact_threshold ?? 0,
    created_at: session.updated_at,
    status: detail.status ?? session.status ?? "idle",
    exit_code: null,
    fatal_error: detail.timeline.fatal_error,
    ended_at: null,
    last_event_seq: detail.timeline.last_event_seq,
  };
}

function resolveSavedProfileId(
  candidateId: string | null,
  modelProfiles: ModelProfileView[],
): string | null {
  return candidateId && modelProfiles.some((profile) => profile.id === candidateId)
    ? candidateId
    : null;
}

function ProfileSelector({
  selectedProfileId,
  modelProfiles,
  isLoading,
  disabled,
  onChange,
}: {
  selectedProfileId: string;
  modelProfiles: ModelProfileView[];
  isLoading: boolean;
  disabled: boolean;
  onChange: (profileId: string) => void;
}) {
  const [isOpen, setIsOpen] = useState(false);

  const selectedProfile = modelProfiles.find((profile) => profile.id === selectedProfileId);
  const label = isLoading && modelProfiles.length === 0
    ? "Loading…"
    : modelProfiles.length === 0
      ? "No profiles"
      : selectedProfile
        ? selectedProfile.name
        : selectedProfileId
          ? "Unavailable"
          : "Select profile";

  return (
    <DropdownMenu open={isOpen} onOpenChange={setIsOpen}>
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          data-topbar-control="profile"
          className="max-w-xs min-w-0 shrink justify-start"
          disabled={disabled}
          aria-label={`Model profile: ${label}`}
        >
          <CpuIcon data-icon="inline-start" />
          <span className="min-w-0 truncate text-left">{label}</span>
          <ChevronDownIcon data-icon="inline-end" />
        </Button>
      </DropdownMenuTrigger>

      {modelProfiles.length > 0 ? (
        <DropdownMenuContent
          data-profile-selector-content=""
          className="max-h-96 w-max max-w-lg min-w-72 overflow-x-hidden overflow-y-auto"
          align="start"
        >
          <DropdownMenuGroup>
            {modelProfiles.map((profile) => {
              const isSelected = profile.id === selectedProfileId;
              return (
                <DropdownMenuItem
                  key={profile.id}
                  data-profile-option=""
                  data-selected={isSelected ? "true" : undefined}
                  className="group/profile w-full min-w-0 items-start"
                  onClick={() => {
                    onChange(profile.id);
                    setIsOpen(false);
                  }}
                >
                  <span className="flex min-h-5 w-4 shrink-0 items-center justify-center">
                    {isSelected ? <CheckIcon aria-hidden="true" /> : null}
                  </span>
                  <span className="flex min-w-0 flex-1 flex-col gap-0.5 text-xs whitespace-normal">
                    <span className="block font-semibold wrap-anywhere text-foreground">{profile.name}</span>
                    <span className="flex min-w-0 flex-wrap items-center gap-1 text-xs wrap-anywhere text-muted-foreground group-data-[selected=true]/profile:text-primary">
                      <span>{profile.provider.name}</span>
                      {profile.model ? (
                        <>
                          <span className="text-border select-none" aria-hidden="true">·</span>
                          <span>{profile.model}</span>
                        </>
                      ) : null}
                      {profile.reasoning_effort ? (
                        <>
                          <span className="text-border select-none" aria-hidden="true">·</span>
                          <span>{profile.reasoning_effort}</span>
                        </>
                      ) : null}
                    </span>
                  </span>
                </DropdownMenuItem>
              );
            })}
          </DropdownMenuGroup>
        </DropdownMenuContent>
      ) : null}
    </DropdownMenu>
  );
}
