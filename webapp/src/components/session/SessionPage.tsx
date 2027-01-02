import { useTranslation } from "react-i18next";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { useSessionStore } from "../../store";
import { EmptyState } from "../shared/EmptyState";
import { Button } from "../ui/button";
import { Composer, type ComposerHandle } from "./Composer";
import { InteractionFormPanel } from "./InteractionFormPanel";
import { ReplySelectionPopover, type ReplyPopoverHandle } from "./ReplySelectionPopover";
import { SESSION_COLUMN_CLASS, SESSION_GUTTER_CLASS, SessionHeading } from "./SessionHeading";
import { SessionControls } from "./SessionMenu";
import { SessionNotices } from "./SessionNotices";
import { SessionSplitLayout } from "./SessionSplitLayout";
import { SessionStatusDialog } from "./SessionStatusDialog";
import { SessionRunSettings, SessionStatusLine } from "./SessionStatusLine";
import { SessionTimeline } from "./SessionTimeline";
import { SessionTodoStrip } from "./TodoStrip";
import { PromptSlot, type TranscriptControl } from "./TimelineNavigation";
import { isToolConfirmation, ToolConfirmation } from "./ToolConfirmation";
import { UserQuestionsPanel } from "./UserQuestionsPanel";
import { SessionActionsContext, type ReplyOptions } from "./sessionActions";
import { useNewSessionPlace, usePlaceChoice } from "./useNewSessionPlace";
import { useSessionDisplay } from "./useSessionDisplay";
import { useSessionMutations } from "./useSessionMutations";
import { useSessionPanels } from "./useSessionPanels";
import { useSessionNavigationShortcuts, useSessionPreferences } from "./useSessionPreferences";
import { useSessionProfile } from "./useSessionProfile";
import { canEnterSessionInput, useLiveSession, useSessionRoute, type SessionRoute } from "./useSessionRoute";
import { useSessionSubmit } from "./useSessionSubmit";
import { useSessionWorkspace } from "./useSessionWorkspace";
import { OpenWorkspaceFileLinkContext, WorkspaceRootContext } from "./workspaceFileLinks";
import { isInWorkspacePanel } from "../workspace/claimFocus";
import { availableViews } from "../workspace/panelViews";

type ConversationProps = {
  route: SessionRoute;
  mutations: ReturnType<typeof useSessionMutations>;
  display: ReturnType<typeof useSessionDisplay>;
  workspace: ReturnType<typeof useSessionWorkspace>;
  composerRef: RefObject<ComposerHandle | null>;
  composerInputEnabled: boolean;
};

function SessionConversation({ route, mutations, display, composerInputEnabled, transcriptRef }: ConversationProps & {
  transcriptRef: RefObject<TranscriptControl | null>;
}) {
  const { routeSessionId, routeSubAgentId, sessionState, selectedRouteSessionKey, isSubAgentRoute } = route;
  const [params] = useSearchParams();
  const { forkSessionMutation, interruptShellToolMutation, requestShellToolInterrupt } = mutations;
  const {
    displayedItems, displayedItemsVersion, subAgentItems, displayedSubAgents, displayedProcessing,
    displayedWaitMessage, displayedTurnElapsedSeconds, displayedTurnCostUsd,
  } = display;
  // Unlike the mutation itself, its functions stay the same, so finished turns do not render again.
  const { mutate: fork, reset: resetFork } = forkSessionMutation;
  const handleForkMessage = useCallback((messageId: string) => {
    if (!routeSessionId || isSubAgentRoute) return;
    resetFork();
    fork({ sessionId: routeSessionId, messageId });
  }, [fork, resetFork, isSubAgentRoute, routeSessionId]);

  return (
    <SessionTimeline
      key={JSON.stringify([selectedRouteSessionKey, routeSubAgentId])}
      targetRunId={isSubAgentRoute ? undefined : params.get("run") ?? undefined}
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
      controlRef={transcriptRef}
    />
  );
}

function SessionQuestions({ route, mutations }: ConversationProps) {
  const { isSubAgentRoute, sessionState } = route;
  const { questionResponseMutation } = mutations;
  const prompt = sessionState?.pendingUserQuestions;
  if (isSubAgentRoute || !prompt) return null;
  const isSubmitting = questionResponseMutation.isPending;
  const errorMessage = questionResponseMutation.error?.message;
  if (prompt.form) {
    const Panel = isToolConfirmation(prompt.prompt_id, prompt.form) ? ToolConfirmation : InteractionFormPanel;
    return (
      <Panel
        key={prompt.prompt_id}
        form={prompt.form}
        isSubmitting={isSubmitting}
        errorMessage={errorMessage}
        onRespond={(response) => questionResponseMutation.mutate(response)}
      />
    );
  }
  return (
    <UserQuestionsPanel
      prompt={prompt}
      isSubmitting={isSubmitting}
      errorMessage={errorMessage ?? null}
      onSubmit={async (answers) => {
        await questionResponseMutation.mutateAsync(answers);
      }}
    />
  );
}

function composerActivity(route: SessionRoute, display: ConversationProps["display"], directSubmitPending: boolean) {
  const { isSubAgentRoute, sessionState, routeSessionId } = route;
  const { displayedProcessing } = display;
  const composerCanStartRun = Boolean(!routeSessionId || (routeSessionId && !sessionState?.liveSessionId));
  const canInterruptActiveTurn = Boolean(
    !isSubAgentRoute
    && sessionState?.liveSessionId
    && !sessionState.sessionEnded
    && !sessionState.inputEnabled,
  );
  const composerIsProcessing = Boolean(
    isSubAgentRoute
    || displayedProcessing?.active
    || directSubmitPending
    || (canInterruptActiveTurn && !sessionState?.pendingUserQuestions),
  );
  const canQueueComposerFollowUp = Boolean(
    !sessionState?.pendingUserQuestions && (isSubAgentRoute || (canInterruptActiveTurn && displayedProcessing?.active)),
  );
  return { canInterruptActiveTurn, composerCanStartRun, composerIsProcessing, canQueueComposerFollowUp };
}

function composerTarget(
  { sessionState, isSubAgentRoute }: SessionRoute,
  { runningSubAgentId }: ConversationProps["display"],
  { handleSubmit }: ReturnType<typeof useSessionSubmit>,
) {
  if (isSubAgentRoute && (!runningSubAgentId || !sessionState?.liveSessionId || sessionState.sessionEnded)) {
    return null;
  }
  const onSubmit: typeof handleSubmit = runningSubAgentId
    ? (payload) => handleSubmit({ ...payload, subAgentId: runningSubAgentId, followUpDelivery: payload.followUpDelivery ?? "checkpoint" })
    : handleSubmit;
  return {
    draftKey: runningSubAgentId,
    onSubmit,
    queuedFollowUps: (sessionState?.queuedFollowUps ?? []).filter((item) => (item.sub_agent_id ?? undefined) === runningSubAgentId),
    restoredInput: isSubAgentRoute ? null : sessionState?.restoredInput,
  };
}

function SessionInput({
  runSettings,
  route, mutations, display, workspace, composerRef, composerInputEnabled, profile, submit, interactiveMode,
}: ConversationProps & {
  runSettings: ReactNode;
  profile: ReturnType<typeof useSessionProfile>;
  submit: ReturnType<typeof useSessionSubmit>;
  interactiveMode: boolean;
}) {
  const { isSubAgentRoute, sessionState, selectedRouteSessionKey } = route;
  const { workspaceQueryKey } = workspace;
  const { sendQueuedFollowUpMutation, cancelQueuedFollowUpMutation, interruptMutation } = mutations;
  const { providerSupportsImages, dictationAvailability, handleTranscribeDictation, handleEnhancePrompt } = profile;
  const { directSubmitPending } = submit;
  const { composerInputHistory } = display;
  const target = composerTarget(route, display, submit);
  const { canInterruptActiveTurn, composerCanStartRun, composerIsProcessing, canQueueComposerFollowUp } =
    composerActivity(route, display, directSubmitPending);
  const consumeRestoredInput = useSessionStore((state) => state.consumeRestoredInput);

  if (!target) return runSettings;
  return (
    <Composer
      key={target.draftKey ?? "main"}
      {...target}
      runSettings={runSettings}
      ref={composerRef}
      inputEnabled={composerInputEnabled}
      sessionEnded={sessionState?.sessionEnded ?? false}
      liveSessionId={sessionState?.liveSessionId ?? null}
      workspaceKey={workspaceQueryKey}
      workspaceFileIndexGeneration={workspace.indexGeneration}
      workspaceFileIndexRevision={workspace.indexRevision}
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
      nextPrompt={!isSubAgentRoute && profile.suggestNextPrompt ? sessionState?.nextPrompt : null}
      onRestoredInputConsumed={() => {
        if (selectedRouteSessionKey) {
          consumeRestoredInput(selectedRouteSessionKey);
        }
      }}
      onInterrupt={() => {
        interruptMutation.mutate();
      }}
    />
  );
}

/** Views of the workspace panel that make sense here. */
function usePanelViews(
  { view, close }: ReturnType<typeof useSessionPanels>,
  { todoItems }: ReturnType<typeof useSessionWorkspace>,
  subAgent: boolean,
) {
  const todo = !subAgent && todoItems.length > 0;
  useEffect(() => {
    if (view === "todo" && !todo) close();
  }, [view, todo, close]);
  return useMemo(() => availableViews({ subAgent, todo, view }), [subAgent, todo, view]);
}

function chatState({ sessionState }: SessionRoute, { displayedProcessing }: ConversationProps["display"]) {
  return { active: Boolean(displayedProcessing?.active), asking: Boolean(sessionState?.pendingUserQuestions) };
}

/** What the chat and the workspace panel share: opening files, and commenting on what is on screen. */
function SessionActions({ workspaceRoot, openFile, composerRef, canReply, quiet, enabled, children }: {
  workspaceRoot: string | undefined;
  openFile: ReturnType<typeof useSessionWorkspace>["openWorkspaceFileLink"];
  composerRef: RefObject<ComposerHandle | null>;
  /** Completed sub-agent views are read-only. */
  canReply: boolean;
  /** The message box is out of sight. */
  quiet: boolean;
  enabled: boolean;
  children: ReactNode;
}) {
  const { t: msg } = useTranslation("ui");
  const replyRef = useRef<ReplyPopoverHandle>(null);
  const actions = useMemo(() => ({
    suggest: (text: string) => composerRef.current?.suggest(text),
    reply: (quote: string, trigger: HTMLElement, options?: ReplyOptions) => replyRef.current?.open(quote, trigger, options),
  }), [composerRef]);
  return (
    <WorkspaceRootContext value={workspaceRoot ?? null}>
      <SessionActionsContext value={enabled ? actions : null}>
        <OpenWorkspaceFileLinkContext value={openFile}>
          {canReply ? (
            <ReplySelectionPopover
              ref={replyRef}
              onAddReply={(...args) => {
                composerRef.current?.addReplySnippet(...args);
                if (quiet) toast(msg("session.addedToYourMessage"), { description: msg("session.goBackToTheChatToSend") });
              }}
            />
          ) : null}
          {children}
        </OpenWorkspaceFileLinkContext>
      </SessionActionsContext>
    </WorkspaceRootContext>
  );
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
  const { t: msg } = useTranslation("ui");
  const navigate = useNavigate();
  const route = useSessionRoute();
  const { sessionState, routeSessionId, isSubAgentRoute, routeSubAgentId, sessionNotFound, sessionDetailError } = route;
  const [statusOpen, setStatusOpen] = useState(false);
  const [promptSlot, setPromptSlot] = useState<HTMLSpanElement | null>(null);
  const composerRef = useRef<ComposerHandle>(null);
  const transcriptRef = useRef<TranscriptControl>(null);
  const panels = useSessionPanels();
  const mutations = useSessionMutations(route);
  const preferences = useSessionPreferences(isSubAgentRoute);
  const composerInputEnabled = canEnterSessionInput(route);
  useEffect(() => {
    // Someone reading in the workspace panel is not interrupted when a turn ends.
    if (composerInputEnabled && !sessionState?.sessionEnded && !isInWorkspacePanel(document.activeElement)) {
      composerRef.current?.focus();
    }
  }, [composerInputEnabled, sessionState?.sessionEnded]);
  useLiveSession(route);
  const placeChoice = usePlaceChoice(!routeSessionId, workspaceKey);
  const workspace = useSessionWorkspace(workspaceRoot, workspaceKey, panels, route, placeChoice.folder);
  const views = usePanelViews(panels, workspace, isSubAgentRoute);
  useSessionNavigationShortcuts(panels, views);
  const profile = useSessionProfile(route, mutations, composerInputEnabled, supportsImageInputs);
  const place = useNewSessionPlace(placeChoice, workspace, {
    isNew: !routeSessionId, worktreeByDefault: profile.worktreeByDefault, creating: mutations.createSessionMutation.isPending,
  });
  const submit = useSessionSubmit({
    folder: workspace.workspaceQueryKey,
    place,
    routeSessionId,
    sessionId: sessionState?.sessionId,
    selectedSavedProfileId: profile.selectedSavedProfileId,
    interactiveMode: preferences.interactiveMode,
    includeToolHistory: preferences.includeToolHistory,
    createSession: mutations.createSessionMutation.mutateAsync,
    setStatusOpen,
  });
  const display = useSessionDisplay(sessionState, isSubAgentRoute ? routeSubAgentId : undefined);
  const focusComposer = useCallback(() => composerRef.current?.focus(), []);
  const chat = chatState(route, display);
  const conversation = { route, mutations, display, workspace, composerRef, composerInputEnabled };
  const runSettings = (
    <SessionRunSettings route={route} preferences={preferences} profile={profile} display={display} />
  );
  const handleNewSession = () => {
    void navigate("/sessions");
  };

  return (
    <SessionActions
      workspaceRoot={workspace.root}
      openFile={workspace.openWorkspaceFileLink}
      composerRef={composerRef}
      canReply={!isSubAgentRoute || Boolean(display.runningSubAgentId)}
      quiet={panels.full}
      enabled={composerInputEnabled && !sessionState?.sessionEnded}
    >
      <SessionSplitLayout
        route={route}
        panels={panels}
        views={views}
        workspace={workspace}
        killBackgroundTaskMutation={mutations.killBackgroundTaskMutation}
        chat={chat}
        onFocusChat={focusComposer}
      >
        <div data-session-chat="" className="@container/chat relative flex min-h-0 flex-1 flex-col overflow-hidden bg-background">
          {statusOpen ? (
            <SessionStatusDialog
              key={routeSessionId ?? "draft"}
              sessionId={routeSessionId ?? sessionState?.sessionId ?? null}
              usage={sessionState?.sessionUsage ?? null}
              compactThreshold={sessionState?.runtime?.compact_threshold ?? null}
              onClose={() => setStatusOpen(false)}
            />
          ) : null}
          <SessionControls
            session={sessionNotFound ? null : route.loadedSessionRecord}
            subAgent={isSubAgentRoute}
            panel={{ views, view: panels.view, show: panels.show }}
            transcriptRef={transcriptRef}
            focusComposer={focusComposer}
          />
          <SessionHeading route={route} display={display} promptRef={setPromptSlot} />
          <SessionNotices route={route} mutations={mutations} inputWarnings={submit.inputWarnings} />
          {sessionNotFound ? (
            <EmptyState
              title={msg("session.sessionNotFound")}
              description={
                sessionDetailError instanceof Error
                  ? sessionDetailError.message
                  : msg("session.thisSessionDoesNotExistInThe")
              }
              action={
                <Button type="button" onClick={handleNewSession}>
                  {msg("session.startNewSession")}
                </Button>
              }
            />
          ) : (
            <>
              <PromptSlot value={promptSlot}>
                <SessionConversation {...conversation} transcriptRef={transcriptRef} />
              </PromptSlot>
              <SessionQuestions {...conversation} />
            </>
          )}
          <div className={`shrink-0 pb-3 ${SESSION_GUTTER_CLASS}`}>
            <SessionTodoStrip route={route} items={workspace.todoItems} chat={chat} onOpen={panels.showTodo} />
            <div data-session-deck="" className={`rounded-3xl border bg-sidebar p-1 shadow-sm ${SESSION_COLUMN_CLASS}`}>
              <SessionStatusLine route={route} panels={panels} workspace={workspace} place={place} focusComposer={focusComposer} />
              {sessionNotFound ? runSettings : (
                <SessionInput
                  {...conversation}
                  runSettings={runSettings}
                  profile={profile}
                  submit={submit}
                  interactiveMode={preferences.interactiveMode}
                />
              )}
            </div>
          </div>
        </div>
      </SessionSplitLayout>
    </SessionActions>
  );
}
