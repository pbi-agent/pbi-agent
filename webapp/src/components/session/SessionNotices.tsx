import { AlertTriangleIcon } from "lucide-react";
import { Alert, AlertDescription } from "../ui/alert";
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
  const { sessionState, isSubAgentRoute, sessionDetailLoadError } = route;
  const rawConnection = sessionState?.connection ?? "disconnected";
  const recoveryNotice = rawConnection === "reconnecting"
    ? "Connection lost. Reconnecting to the live stream..."
    : rawConnection === "recovering"
      ? "Recovering the session from the latest snapshot..."
      : null;
  const recoveryFailed = rawConnection === "recovery_failed"
    ? "Unable to recover the live stream. Refresh the session to reload the latest snapshot."
    : null;

  return (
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
  );
}
