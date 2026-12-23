import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangleIcon } from "lucide-react";
import { fetchBootstrap, fetchConfigBootstrap } from "../api";
import { useSettingsDialog } from "../hooks/useSettingsDialog";
import { useSidebarShortcut } from "../hooks/useSidebar";
import { SessionAttentionContext, useSessionAttention } from "../hooks/useSessionAttention";
import { useTaskEvents } from "../hooks/useTaskEvents";
import { AskUserNotificationEffects } from "./notifications/AskUserNotificationEffects";
import { showMemoryToast } from "./notifications/memoryToast";
import { SessionEndedNotificationEffects } from "./notifications/SessionEndedNotificationEffects";
import { SessionFinishedNotificationEffects } from "./notifications/SessionFinishedNotificationEffects";
import { LoadingSpinner } from "./shared/LoadingSpinner";
import { OnboardingModal } from "./OnboardingModal";
import { AppSidebarLayout } from "./AppSidebar";
import { Alert, AlertDescription } from "./ui/alert";
import { Toaster } from "./ui/sonner";

const SessionPage = lazy(() =>
  import("./session/SessionPage").then((m) => ({ default: m.SessionPage })),
);
const BoardPage = lazy(() =>
  import("./board/BoardPage").then((m) => ({ default: m.BoardPage })),
);
const SettingsPage = lazy(() =>
  import("./settings/SettingsPage").then((m) => ({ default: m.SettingsPage })),
);
const DashboardPage = lazy(() =>
  import("./dashboard/DashboardPage").then((m) => ({ default: m.DashboardPage })),
);

export function AppShell() {
  // Global Cmd/Ctrl+B sidebar toggle, available on every route.
  useSidebarShortcut();
  const navigate = useNavigate();

  const bootstrapQuery = useQuery({
    queryKey: ["bootstrap"],
    queryFn: fetchBootstrap,
    staleTime: 30_000,
  });

  const configBootstrapQuery = useQuery({
    queryKey: ["config-bootstrap"],
    queryFn: fetchConfigBootstrap,
    staleTime: 30_000,
  });

  const bootstrap = bootstrapQuery.data;
  const configBootstrap = configBootstrapQuery.data;
  const handleWorkspaceSwitched = useCallback(() => {
    void navigate("/sessions");
  }, [navigate]);
  const { unread, onTurnActivity } = useSessionAttention(bootstrap?.workspace_key);
  const liveSessionEvents = useTaskEvents(
    bootstrap?.workspace_key,
    handleWorkspaceSwitched,
    onTurnActivity,
    showMemoryToast,
  );

  const requiresOnboarding = configBootstrap
    ? configBootstrap.model_profiles.length === 0
    : false;

  const [dismissedOnboardingOnSettings, setDismissedOnboardingOnSettings] = useState(false);
  const { open: settingsOpen, openSettings } = useSettingsDialog();

  // Auto-open settings when onboarding is required
  useEffect(() => {
    if (requiresOnboarding && !settingsOpen) {
      openSettings();
    }
  }, [requiresOnboarding]); // eslint-disable-line react-hooks/exhaustive-deps

  const showOnboardingModal = requiresOnboarding && !(
    settingsOpen && dismissedOnboardingOnSettings
  );

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-background text-foreground">
      {/* Clear of the top bar controls and the composer. */}
      <Toaster closeButton position="top-right" offset={{ top: 60 }} mobileOffset={{ top: 60 }} />
      <AskUserNotificationEffects />
      <SessionFinishedNotificationEffects />
      <SessionEndedNotificationEffects
        liveSessionEvents={liveSessionEvents}
        liveSessions={bootstrap?.live_sessions ?? []}
        tasks={bootstrap?.tasks ?? []}
      />
      {(bootstrap?.hook_warnings ?? []).map((warning) => (
        <div key={warning} className="shrink-0 border-b border-border bg-background px-5 py-3">
          <Alert>
            <AlertTriangleIcon />
            <AlertDescription>{warning}</AlertDescription>
          </Alert>
        </div>
      ))}

      <SessionAttentionContext value={unread}>
        <Suspense fallback={<div className="flex justify-center p-16"><LoadingSpinner size="lg" /></div>}>
          <Routes>
            <Route path="/" element={<Navigate to="/sessions" replace />} />
            <Route
              path="/sessions"
              element={
                <SessionPage
                  workspaceRoot={bootstrap?.workspace_root}
                  workspaceKey={bootstrap?.workspace_key}
                  supportsImageInputs={bootstrap?.supports_image_inputs ?? false}
                />
              }
            />
            <Route
              path="/sessions/:sessionId/sub-agents/:subAgentId"
              element={
                <SessionPage
                  workspaceRoot={bootstrap?.workspace_root}
                  workspaceKey={bootstrap?.workspace_key}
                  supportsImageInputs={bootstrap?.supports_image_inputs ?? false}
                />
              }
            />
            <Route
              path="/sessions/:sessionId"
              element={
                <SessionPage
                  workspaceRoot={bootstrap?.workspace_root}
                  workspaceKey={bootstrap?.workspace_key}
                  supportsImageInputs={bootstrap?.supports_image_inputs ?? false}
                />
              }
            />
            <Route
              path="/board"
              element={(
                <AppSidebarLayout>
                  <BoardPage />
                </AppSidebarLayout>
              )}
            />
            <Route
              path="/dashboard"
              element={(
                <AppSidebarLayout>
                  <DashboardPage />
                </AppSidebarLayout>
              )}
            />
            <Route path="/settings" element={<Navigate to="/sessions" replace />} />
          </Routes>
        </Suspense>
      </SessionAttentionContext>

      <Suspense>
        <SettingsPage />
      </Suspense>

      {showOnboardingModal && (
        <OnboardingModal
          openSettings={openSettings}
          isOnSettingsPage={settingsOpen}
          onDismissOnSettings={() => {
            setDismissedOnboardingOnSettings(true);
          }}
        />
      )}
    </div>
  );
}
