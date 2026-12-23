import { ArrowLeftIcon } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useSessionStore } from "../../store";
import { EmptyState } from "../shared/EmptyState";
import { Button } from "../ui/button";
import { Composer, type ComposerHandle } from "./Composer";
import { InteractionFormPanel } from "./InteractionFormPanel";
import { ReplySelectionPopover, type ReplyPopoverHandle } from "./ReplySelectionPopover";
import { SessionNotices } from "./SessionNotices";
import { SessionSplitLayout } from "./SessionSplitLayout";
import { SessionStatusDialog } from "./SessionStatusDialog";
import { SessionTimeline } from "./SessionTimeline";
import { SessionTopbar } from "./SessionTopbar";
import { UserQuestionsPanel } from "./UserQuestionsPanel";
import { WorkspaceChanges } from "./WorkspaceChanges";
import { SessionActionsContext } from "./sessionActions";
import { useSessionDisplay } from "./useSessionDisplay";
import { useSessionMutations } from "./useSessionMutations";
import { useSessionPanels } from "./useSessionPanels";
import { useSessionNavigationShortcuts, useSessionPreferences } from "./useSessionPreferences";
import { useSessionProfile } from "./useSessionProfile";
import { canEnterSessionInput, useLiveSession, useSessionRoute, type SessionRoute } from "./useSessionRoute";
import { useSessionSubmit } from "./useSessionSubmit";
import { useSessionWorkspace } from "./useSessionWorkspace";
import { OpenWorkspaceFileLinkContext, WorkspaceRootContext } from "./workspaceFileLinks";

type ConversationProps = {
  route: SessionRoute;
  mutations: ReturnType<typeof useSessionMutations>;
  display: ReturnType<typeof useSessionDisplay>;
  workspace: ReturnType<typeof useSessionWorkspace>;
  composerRef: RefObject<ComposerHandle | null>;
  composerInputEnabled: boolean;
};

function SessionConversation({
  route, mutations, display, workspace, composerRef, composerInputEnabled, workspaceRoot,
}: ConversationProps & { workspaceRoot: string | undefined }) {
  const { routeSessionId, routeSubAgentId, sessionState, selectedRouteSessionKey, isSubAgentRoute } = route;
  const { forkSessionMutation, interruptShellToolMutation, requestShellToolInterrupt } = mutations;
  const { openWorkspaceFileLink } = workspace;
  const {
    displayedItems, displayedItemsVersion, subAgentItems, displayedSubAgents, displayedProcessing,
    displayedWaitMessage, displayedTurnElapsedSeconds, displayedTurnCostUsd,
  } = display;
  const replyRef = useRef<ReplyPopoverHandle>(null);
  const sessionActions = useMemo(() => ({
    suggest: (text: string) => composerRef.current?.suggest(text),
    reply: (quote: string, trigger: HTMLElement) => replyRef.current?.open(quote, trigger),
  }), [composerRef]);
  const handleForkMessage = useCallback((messageId: string) => {
    if (!routeSessionId || isSubAgentRoute) return;
    forkSessionMutation.reset();
    forkSessionMutation.mutate({ sessionId: routeSessionId, messageId });
  }, [forkSessionMutation, isSubAgentRoute, routeSessionId]);

  return (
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
    </>
  );
}

function SessionQuestions({ route, mutations, workspace, workspaceRoot }: ConversationProps & { workspaceRoot: string | undefined }) {
  const { isSubAgentRoute, sessionState } = route;
  const { questionResponseMutation } = mutations;
  return !isSubAgentRoute && sessionState?.pendingUserQuestions?.form ? (
    <WorkspaceRootContext.Provider value={workspaceRoot ?? null}>
      <OpenWorkspaceFileLinkContext.Provider value={workspace.openWorkspaceFileLink}>
        <InteractionFormPanel
          key={sessionState.pendingUserQuestions.prompt_id}
          form={sessionState.pendingUserQuestions.form}
          isSubmitting={questionResponseMutation.isPending}
          errorMessage={questionResponseMutation.error?.message}
          onRespond={(response) => questionResponseMutation.mutate(response)}
        />
      </OpenWorkspaceFileLinkContext.Provider>
    </WorkspaceRootContext.Provider>
  ) : !isSubAgentRoute && sessionState?.pendingUserQuestions ? (
    <UserQuestionsPanel
      prompt={sessionState.pendingUserQuestions}
      isSubmitting={questionResponseMutation.isPending}
      errorMessage={questionResponseMutation.error?.message ?? null}
      onSubmit={async (answers) => {
        await questionResponseMutation.mutateAsync(answers);
      }}
    />
  ) : null;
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
    displayedProcessing?.active
    || directSubmitPending
    || (canInterruptActiveTurn && !sessionState?.pendingUserQuestions),
  );
  const canQueueComposerFollowUp = Boolean(
    canInterruptActiveTurn && !sessionState?.pendingUserQuestions && displayedProcessing?.active,
  );
  return { canInterruptActiveTurn, composerCanStartRun, composerIsProcessing, canQueueComposerFollowUp };
}

function SessionInput({
  route, mutations, display, workspace, composerRef, composerInputEnabled, panels, profile, submit, interactiveMode,
}: ConversationProps & {
  panels: ReturnType<typeof useSessionPanels>;
  profile: ReturnType<typeof useSessionProfile>;
  submit: ReturnType<typeof useSessionSubmit>;
  interactiveMode: boolean;
}) {
  const { isSubAgentRoute, routeSessionId, sessionState, selectedRouteSessionKey } = route;
  const { fileTreeOpen, setSidePanel } = panels;
  const { tree, changedFiles, workspaceQueryKey, branchIndicator } = workspace;
  const { sendQueuedFollowUpMutation, cancelQueuedFollowUpMutation, interruptMutation } = mutations;
  const { providerSupportsImages, dictationAvailability, handleTranscribeDictation, handleEnhancePrompt } = profile;
  const { directSubmitPending, handleSubmit } = submit;
  const { composerInputHistory } = display;
  const { canInterruptActiveTurn, composerCanStartRun, composerIsProcessing, canQueueComposerFollowUp } =
    composerActivity(route, display, directSubmitPending);
  const consumeRestoredInput = useSessionStore((state) => state.consumeRestoredInput);

  return isSubAgentRoute && routeSessionId ? (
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
  const navigate = useNavigate();
  const route = useSessionRoute();
  const { sessionState, routeSessionId, isSubAgentRoute, routeSubAgentId, sessionNotFound, sessionDetailError } = route;
  const [statusOpen, setStatusOpen] = useState(false);
  const composerRef = useRef<ComposerHandle>(null);
  const panels = useSessionPanels();
  const mutations = useSessionMutations(route);
  const preferences = useSessionPreferences(isSubAgentRoute);
  useSessionNavigationShortcuts(panels);
  const composerInputEnabled = canEnterSessionInput(route);
  useEffect(() => {
    if (composerInputEnabled && !sessionState?.sessionEnded) {
      composerRef.current?.focus();
    }
  }, [composerInputEnabled, sessionState?.sessionEnded]);
  useLiveSession(route);
  const workspace = useSessionWorkspace(workspaceRoot, workspaceKey, panels, sessionState);
  const profile = useSessionProfile(route, mutations, composerInputEnabled, supportsImageInputs);
  const submit = useSessionSubmit({
    routeSessionId,
    sessionId: sessionState?.sessionId,
    selectedSavedProfileId: profile.selectedSavedProfileId,
    interactiveMode: preferences.interactiveMode,
    includeToolHistory: preferences.includeToolHistory,
    createSession: mutations.createSessionMutation.mutateAsync,
    setStatusOpen,
  });
  const display = useSessionDisplay(sessionState, isSubAgentRoute ? routeSubAgentId : undefined);
  const conversation = { route, mutations, display, workspace, composerRef, composerInputEnabled };
  const handleNewSession = () => {
    void navigate("/sessions");
  };

  return (
    <SessionSplitLayout
      route={route}
      panels={panels}
      workspace={workspace}
      killBackgroundTaskMutation={mutations.killBackgroundTaskMutation}
    >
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
        <SessionTopbar
          route={route}
          panels={panels}
          workspace={workspace}
          preferences={preferences}
          profile={profile}
          display={display}
          composerInputEnabled={composerInputEnabled}
        />
        <SessionNotices route={route} mutations={mutations} inputWarnings={submit.inputWarnings} />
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
            <SessionConversation {...conversation} workspaceRoot={workspaceRoot} />
            <SessionQuestions {...conversation} workspaceRoot={workspaceRoot} />
            <SessionInput
              {...conversation}
              panels={panels}
              profile={profile}
              submit={submit}
              interactiveMode={preferences.interactiveMode}
            />
          </>
        )}
      </div>
    </SessionSplitLayout>
  );
}
