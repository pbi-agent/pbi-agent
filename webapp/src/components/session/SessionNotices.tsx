import { useTranslation } from "react-i18next";
import { AlertTriangleIcon } from "lucide-react";
import { Alert, AlertDescription } from "../ui/alert";
import { SESSION_COLUMN_CLASS, SESSION_GUTTER_CLASS } from "./SessionHeading";
import type { useSessionMutations } from "./useSessionMutations";
import type { SessionRoute } from "./useSessionRoute";

function MutationError({ error }: { error: Error | null }) {
  return error ? (
    <Alert variant="destructive">
      <AlertTriangleIcon />
      <AlertDescription>{error.message}</AlertDescription>
    </Alert>
  ) : null;
}

export function SessionNotices({ route, mutations, inputWarnings }: {
  route: SessionRoute;
  mutations: ReturnType<typeof useSessionMutations>;
  inputWarnings: string[];
}) {
  const { t: msg } = useTranslation("ui");
  const { sessionState, isSubAgentRoute, sessionDetailLoadError } = route;
  const rawConnection = sessionState?.connection ?? "disconnected";
  const recoveryNotice = rawConnection === "reconnecting"
    ? msg("session.connectionLostReconnectingToTheLiveStream")
    : rawConnection === "recovering"
      ? msg("session.recoveringTheSessionFromTheLatestSnapshot")
      : null;
  const recoveryFailed = rawConnection === "recovery_failed"
    ? msg("session.unableToRecoverTheLiveStreamRefresh")
    : null;

  return (
    <div className={`group/notices shrink-0 ${SESSION_GUTTER_CLASS}`}>
      {/* Without a heading above, stay clear of the floating sidebar button. */}
      <div className={`flex flex-col gap-2 pb-2 empty:hidden in-data-[sidebar-state=collapsed]:group-first/notices:pt-12 ${SESSION_COLUMN_CLASS}`}>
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
        <MutationError error={mutations.createSessionMutation.error} />
        <MutationError error={mutations.setSessionProfileMutation.error} />
        <MutationError error={mutations.forkSessionMutation.error} />
        <MutationError error={mutations.setActiveProfileMutation.error} />
        {!isSubAgentRoute && <MutationError error={mutations.interruptMutation.error} />}
        <MutationError error={mutations.interruptShellToolMutation.error} />
        {!isSubAgentRoute && <MutationError error={mutations.sendQueuedFollowUpMutation.error} />}
        {!isSubAgentRoute && <MutationError error={mutations.cancelQueuedFollowUpMutation.error} />}
        {sessionDetailLoadError ? (
          <Alert variant="destructive">
            <AlertTriangleIcon />
            <AlertDescription>{sessionDetailLoadError}</AlertDescription>
          </Alert>
        ) : null}
      </div>
    </div>
  );
}
