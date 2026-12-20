import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangleIcon,
  ArrowLeftIcon,
  ChevronRightIcon,
  HistoryIcon,
  LayersIcon,
  LayoutDashboardIcon,
  ListChecksIcon,
  PanelRightIcon,
  SquareTerminalIcon,
} from "lucide-react";
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  ApiError,
  fetchConfigBootstrap,
  fetchSessionDetail,
  fetchSessions,
  fetchWorkspaceFileTree,
  refreshWorkspaceFileTree,
  transcribeSttAudio,
} from "../../api";
import { useExpandableSidePanel } from "../../hooks/useExpandableSidePanel";
import { localSttDownloadPercent, useLocalSttStatus } from "../../hooks/useLocalSttStatus";
import { useSessionEvents } from "../../hooks/useSessionEvents";
import { useSidebarStore } from "../../hooks/useSidebar";
import { cn } from "../../lib/utils";
import { getSavedSessionKey, useSessionStore } from "../../store";
import type { LocalSttStatus, ProviderView, WorkspaceFileTreePayload } from "../../types";
import { LOCAL_STT_PROVIDER_ID } from "../../types";
import { AppSidebarLayout } from "../AppSidebar";
import { TruncatedText } from "../TruncatedText";
import { WorkspaceBadge } from "../WorkspaceBadge";
import { EmptyState } from "../shared/EmptyState";
import { Alert, AlertDescription } from "../ui/alert";
import { Button } from "../ui/button";
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "../ui/resizable";
import { Separator } from "../ui/separator";
import { Toggle } from "../ui/toggle";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";
import { BackgroundTasksPanel } from "./BackgroundTasksPanel";
import { BranchIndicator } from "./BranchIndicator";
import { Composer, type ComposerHandle } from "./Composer";
import { ConnectionBadge } from "./ConnectionBadge";
import { InteractionFormPanel } from "./InteractionFormPanel";
import { ProfileSelector, resolveSavedProfileId } from "./ProfileSelector";
import { ReplySelectionPopover, type ReplyPopoverHandle } from "./ReplySelectionPopover";
import { RunHistory } from "./RunHistory";
import { SessionStatusDialog } from "./SessionStatusDialog";
import { SessionTimeline } from "./SessionTimeline";
import { TodoPanel, findTodoFilePaths } from "./TodoPanel";
import { UsageBar } from "./UsageBar";
import { UserQuestionsPanel } from "./UserQuestionsPanel";
import { WorkspaceChanges } from "./WorkspaceChanges";
import { SessionActionsContext } from "./sessionActions";
import { useSessionDisplay } from "./useSessionDisplay";
import { useSessionHydration } from "./useSessionHydration";
import { useSessionMutations } from "./useSessionMutations";
import { isFilesSidePanel, useSessionPanels, useSidePanelTransition } from "./useSessionPanels";
import { useSessionSubmit } from "./useSessionSubmit";
import {
  OpenWorkspaceFileLinkContext,
  WorkspaceRootContext,
  workspaceFileTargetForLink,
} from "./workspaceFileLinks";
import {
  WORKSPACE_FILE_TREE_STALE_TIME_MS,
  workspaceFileTreeQueryKey,
  workspaceFileTreeRefetchInterval,
} from "./workspaceFileTreeQueries";

const TerminalPanel = lazy(() =>
  import("../terminal/TerminalPanel").then((module) => ({ default: module.TerminalPanel })),
);
const WorkspaceFileTreePanel = lazy(() =>
  import("./WorkspaceFileTreePanel").then((module) => ({ default: module.WorkspaceFileTreePanel })),
);

const TOOL_HISTORY_SHORTCUT = "Alt+Shift+H";
const WORKSPACE_EXPLORER_SHORTCUT = "Alt+Shift+E";
const TODO_SHORTCUT = "Alt+Shift+T";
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

const CHANGE_DOT_CLASS =
  "pointer-events-none absolute top-1 right-1 size-2 rounded-full bg-primary ring-2 ring-background";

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
  const {
    sidePanel, setSidePanel, fileTreeOpen, backgroundPanelOpen,
    terminalPanelOpen, todoPanelOpen, setFileTreeOpen,
  } = useSessionPanels();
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
  }, [client, setSidePanel, workspaceFileTreeKey, workspaceQueryKey, workspaceRoot]);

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

  const {
    createSessionMutation,
    forkSessionMutation,
    questionResponseMutation,
    interruptMutation,
    interruptShellToolMutation,
    requestShellToolInterrupt,
    sendQueuedFollowUpMutation,
    cancelQueuedFollowUpMutation,
    killBackgroundTaskMutation,
    setSessionProfileMutation,
    setActiveProfileMutation,
    enhancePromptMutation,
  } = useSessionMutations({ routeSessionId, routeSubAgentId, selectedRouteSessionKey, sessionState });
  const runningBackgroundTaskCount = (sessionState?.backgroundTasks ?? [])
    .filter((task) => task.status === "running" && task.mode !== "foreground").length;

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
  }, [setSidePanel]);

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

  useSessionHydration(routeSessionId, sessionDetailQuery.isSuccess ? sessionDetailQuery.data : undefined);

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

  const { handleSubmit, directSubmitPending, inputWarnings } = useSessionSubmit({
    routeSessionId,
    sessionId: sessionState?.sessionId,
    selectedSavedProfileId,
    interactiveMode,
    includeToolHistory,
    createSession: createSessionMutation.mutateAsync,
    setStatusOpen,
  });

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
  const {
    selectedSubAgent, displayedItems, displayedItemsVersion, subAgentItems, composerInputHistory,
    displayedSubAgents, displayedProcessing, displayedWaitMessage, displayedTurnElapsedSeconds,
    displayedTurnCostUsd, displayedUsage,
  } = useSessionDisplay(sessionState, isSubAgentRoute ? routeSubAgentId : undefined);
  const composerIsProcessing = Boolean(
    displayedProcessing?.active
    || directSubmitPending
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
                <Suspense fallback={<div role="status">Loading workspace explorer…</div>}>
                  <WorkspaceFileTreePanel
                    key={workspaceQueryKey}
                    workspaceKey={workspaceQueryKey}
                    fileReveal={fileReveal?.workspaceKey === workspaceQueryKey ? fileReveal : null}
                    onClose={() => setFileTreeOpen(false)}
                  />
                </Suspense>
              ) : renderedPanel === "terminal" ? (
                <Suspense fallback={<div role="status">Loading terminal…</div>}>
                  <TerminalPanel onClose={() => setSidePanel(null)} />
                </Suspense>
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
