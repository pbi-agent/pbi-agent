import { lazy, Suspense, useCallback, useEffect, useRef } from "react";
import { Navigate, Outlet, Route, Routes, useLocation, useMatch, useNavigate, type Location } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangleIcon } from "lucide-react";
import { fetchBootstrap, fetchConfigBootstrap } from "../api";
import { settingsUrl, useSettingsDialog } from "../hooks/useSettingsDialog";
import { useSidebarShortcut } from "../hooks/useSidebar";
import { SessionAttentionContext, useSessionAttention } from "../hooks/useSessionAttention";
import { useTaskEvents } from "../hooks/useTaskEvents";
import { AskUserNotificationEffects } from "./notifications/AskUserNotificationEffects";
import { showMemoryToast } from "./notifications/memoryToast";
import { SessionEndedNotificationEffects } from "./notifications/SessionEndedNotificationEffects";
import { useSessionNotifications } from "../hooks/useSessionNotifications";
import { useScheduleList } from "./schedules/useSchedules";
import { LoadingSpinner } from "./shared/LoadingSpinner";
import { WorkspaceHidden } from "../hooks/workspaceHidden";
import { AppSidebarLayout } from "./AppSidebar";
import { Alert, AlertDescription } from "./ui/alert";
import { Toaster } from "./ui/sonner";

const loadSessionPage = () => import("./session/SessionPage");
const loadBoardPage = () => import("./board/BoardPage");
const loadSchedulesPage = () => import("./schedules/SchedulesPage");
const loadDashboardPage = () => import("./dashboard/DashboardPage");

const SessionPage = lazy(() => loadSessionPage().then((m) => ({ default: m.SessionPage })));
const BoardPage = lazy(() => loadBoardPage().then((m) => ({ default: m.BoardPage })));
const SchedulesPage = lazy(() => loadSchedulesPage().then((m) => ({ default: m.SchedulesPage })));
const SettingsPage = lazy(() =>
  import("./settings/SettingsPage").then((m) => ({ default: m.SettingsPage })),
);
const RunAnalysisPage = lazy(() => import("./dashboard/RunAnalysisPage"));
const DashboardPage = lazy(() => loadDashboardPage().then((m) => ({ default: m.DashboardPage })));

const PAGE_PRELOAD_DELAY_MS = 1_500;

/** Loads the other pages once startup is over, so a first visit does not stall the sidebar animation. */
function usePagePreload() {
  useEffect(() => {
    const timer = window.setTimeout(() => {
      // A failed preload is retried, and reported, when the page is opened.
      void Promise.allSettled([loadSessionPage(), loadBoardPage(), loadSchedulesPage(), loadDashboardPage()]);
    }, PAGE_PRELOAD_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, []);
}

function useSettingsNavigation(needsSetup: boolean) {
  const location = useLocation();
  const navigate = useNavigate();
  const settings = Boolean(useMatch("/settings"));
  // Keep the live workspace mounted across Settings, including unsent attachments.
  const state = location.state as { settingsOrigin?: Location } | null;
  const background = state?.settingsOrigin;
  const previousFocus = useRef<HTMLElement | null>(null);
  const prompted = useRef(false);
  const { requested, activeTab, clearRequest } = useSettingsDialog();
  useEffect(() => {
    if (!settings) {
      previousFocus.current?.focus({ preventScroll: true });
      previousFocus.current = null;
    }
  }, [location, settings]);
  useEffect(() => {
    const setup = needsSetup && !prompted.current;
    if (setup) prompted.current = true;
    if (requested) clearRequest();
    if (!settings && (requested || setup)) {
      previousFocus.current = document.activeElement as HTMLElement | null;
      void navigate(settingsUrl(activeTab), { state: { settingsOrigin: location } });
    }
  }, [requested, activeTab, clearRequest, needsSetup, settings, navigate, location]);

  useEffect(() => {
    function handleShortcut(event: KeyboardEvent) {
      if (event.key !== "," || event.ctrlKey === event.metaKey || event.shiftKey || event.altKey) return;
      if (event.defaultPrevented || event.isComposing) return;
      event.preventDefault();
      if (settings || event.repeat || document.querySelector('[aria-modal="true"], [role="dialog"][data-state="open"], [role="alertdialog"][data-state="open"]')) return;
      useSettingsDialog.getState().openSettings();
    }
    window.addEventListener("keydown", handleShortcut);
    return () => window.removeEventListener("keydown", handleShortcut);
  }, [settings]);

  function closeSettings() {
    if (background) void navigate(-1);
    else void navigate("/sessions", { replace: true });
  }

  return { settings, workspace: settings && background ? background : location, closeSettings };
}

export function AppShell() {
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
  const notifications = useSessionNotifications(bootstrap?.workspace_key);
  const { unread, onTurnActivity } = useSessionAttention(bootstrap?.workspace_key);
  const liveSessionEvents = useTaskEvents(
    bootstrap?.workspace_key,
    handleWorkspaceSwitched,
    (event) => {
      notifications.activity(event);
      if (event.payload.activity !== "input") onTurnActivity(event);
    },
    showMemoryToast,
  );

  const schedules = useScheduleList();
  const { settings, workspace, closeSettings } = useSettingsNavigation(configBootstrap?.model_profiles.length === 0);
  useSidebarShortcut(!settings);
  usePagePreload();

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-background text-foreground">
      {/* Clear of the top bar controls and the composer. */}
      <Toaster closeButton position="top-right" offset={{ top: 60 }} mobileOffset={{ top: 60 }} />
      <AskUserNotificationEffects prompt={notifications.prompt} />
      <SessionEndedNotificationEffects
        notify={notifications.notify}
        liveSessionEvents={liveSessionEvents}
        liveSessions={bootstrap?.live_sessions ?? []}
        tasks={bootstrap?.tasks ?? []}
        schedules={schedules}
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
        <WorkspaceHidden value={settings}>
          <div className="contents" inert={settings}>
            <Routes location={workspace}>
              <Route path="/" element={<Navigate to="/sessions" replace />} />
              {/* One sidebar for every page, so its animation survives navigation. */}
              <Route
                element={(
                  <AppSidebarLayout>
                    <Suspense fallback={settings ? null : <div className="flex justify-center p-16"><LoadingSpinner size="lg" /></div>}>
                      <Outlet />
                    </Suspense>
                  </AppSidebarLayout>
                )}
              >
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
                <Route path="/board" element={<BoardPage />} />
                <Route path="/schedules" element={<SchedulesPage />} />
                <Route path="/schedules/:scheduleId" element={<SchedulesPage />} />
                <Route path="/dashboard/runs/:runId" element={<RunAnalysisPage />} />
                <Route path="/dashboard" element={<DashboardPage />} />
              </Route>
              <Route path="/settings" element={null} />
            </Routes>
          </div>
        </WorkspaceHidden>
      </SessionAttentionContext>

      {settings && (
        <div className="fixed inset-0 z-50 flex flex-col bg-black/10 backdrop-blur-xs">
          <Suspense fallback={<div className="m-auto"><LoadingSpinner /></div>}>
            <SettingsPage onClose={closeSettings} />
          </Suspense>
        </div>
      )}
    </div>
  );
}
