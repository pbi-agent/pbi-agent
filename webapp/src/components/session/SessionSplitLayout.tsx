import { lazy, Suspense, type ReactNode } from "react";
import { useExpandableSidePanel } from "../../hooks/useExpandableSidePanel";
import { AppSidebarLayout } from "../AppSidebar";
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "../ui/resizable";
import { BackgroundTasksPanel } from "./BackgroundTasksPanel";
import { TodoPanel } from "./TodoPanel";
import type { useSessionMutations } from "./useSessionMutations";
import { isFilesSidePanel, type useSessionPanels, useSidePanelTransition } from "./useSessionPanels";
import type { SessionRoute } from "./useSessionRoute";
import type { useSessionWorkspace } from "./useSessionWorkspace";

const TerminalPanel = lazy(() =>
  import("../terminal/TerminalPanel").then((module) => ({ default: module.TerminalPanel })),
);
const WorkspaceFileTreePanel = lazy(() =>
  import("./WorkspaceFileTreePanel").then((module) => ({ default: module.WorkspaceFileTreePanel })),
);

function visibleSessionPanel(
  { sidePanel, fileTreeOpen, terminalPanelOpen, todoPanelOpen }: ReturnType<typeof useSessionPanels>,
  isSubAgentRoute: boolean,
) {
  return fileTreeOpen || terminalPanelOpen || todoPanelOpen || !isSubAgentRoute ? sidePanel : null;
}

export function SessionSplitLayout({ route, panels, workspace, killBackgroundTaskMutation, children }: {
  route: SessionRoute;
  panels: ReturnType<typeof useSessionPanels>;
  workspace: ReturnType<typeof useSessionWorkspace>;
  killBackgroundTaskMutation: ReturnType<typeof useSessionMutations>["killBackgroundTaskMutation"];
  children: ReactNode;
}) {
  const { sessionState, routeSessionId, selectedRouteSessionKey, isSubAgentRoute } = route;
  const { setSidePanel, setFileTreeOpen } = panels;
  const { workspaceQueryKey, todoFilePaths } = workspace;
  const visiblePanel = visibleSessionPanel(panels, isSubAgentRoute);
  const sidePanelVisible = visiblePanel !== null;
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
            {children}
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
