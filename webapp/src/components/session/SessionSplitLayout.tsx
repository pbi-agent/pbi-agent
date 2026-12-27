import { useTranslation } from "react-i18next";
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { useIsMobile } from "../../hooks/use-mobile";
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "../ui/resizable";
import { DIVIDER_ATTRIBUTE, isInWorkspacePanel } from "../workspace/claimFocus";
import { WorkspaceToggle } from "../workspace/WorkspaceToggle";
import { usePanelPreferences } from "../workspace/panelPreferences";
import { WorkspacePanel, preloadPanelViews, type ChatState } from "../workspace/WorkspacePanel";
import type { useSessionMutations } from "./useSessionMutations";
import { usePanelSlide, type PanelView, type useSessionPanels } from "./useSessionPanels";
import type { SessionRoute } from "./useSessionRoute";
import type { useSessionWorkspace } from "./useSessionWorkspace";

const PRELOAD_DELAY_MS = 2_000;
const MIN_PANEL = 25;
const MAX_PANEL = 70;

function clampPanel(percent: number) {
  return Math.min(MAX_PANEL, Math.max(MIN_PANEL, percent));
}

/** The space next to the chat. It opens as wide as it was left. */
function PanelColumn({ slide, open, fixed, children }: {
  slide: ReturnType<typeof usePanelSlide>;
  open: boolean;
  /** The panel covers the window, so there is no edge to drag. */
  fixed: boolean;
  children: ReactNode;
}) {
  const { t: msg } = useTranslation("ui");
  const [width] = useState(() => clampPanel(usePanelPreferences.getState().width));
  const { elementRef, prepare } = slide;
  useLayoutEffect(() => prepare(elementRef.current, width), [elementRef, prepare, width]);
  return (
    <>
      <ResizableHandle
        variant="gap"
        disabled={!open || fixed}
        aria-label={msg("session.resizeWorkspacePanel")}
        {...{ [DIVIDER_ATTRIBUTE]: "" }}
      />
      <ResizablePanel
        id="session-files"
        elementRef={elementRef}
        inert={!open}
        defaultSize={`${width}%`}
        minSize={`${MIN_PANEL}%`}
        className="overflow-hidden!"
      >
        <div data-slot="panel-column">{children}</div>
      </ResizablePanel>
    </>
  );
}

export function SessionSplitLayout({ route, panels, views, workspace, killBackgroundTaskMutation, chat, onFocusChat, children }: {
  route: SessionRoute;
  panels: ReturnType<typeof useSessionPanels>;
  views: PanelView[];
  workspace: ReturnType<typeof useSessionWorkspace>;
  killBackgroundTaskMutation: ReturnType<typeof useSessionMutations>["killBackgroundTaskMutation"];
  chat: ChatState;
  onFocusChat: () => void;
  children: ReactNode;
}) {
  const { sessionState, routeSessionId, selectedRouteSessionKey } = route;
  const view = panels.view !== null && views.includes(panels.view) ? panels.view : null;
  const slide = usePanelSlide(view);
  // Next to a chat on a phone there is no room for anything.
  const mobile = useIsMobile();
  const full = panels.full || mobile;
  const setPreferences = usePanelPreferences((state) => state.set);

  // However the panel was closed, whoever was working in it goes on in the chat.
  const open = view !== null;
  const wasOpen = useRef(open);
  useEffect(() => {
    if (wasOpen.current && !open) {
      const { activeElement } = document;
      if (activeElement === document.body || isInWorkspacePanel(activeElement)) onFocusChat();
    }
    wasOpen.current = open;
  }, [onFocusChat, open]);

  useEffect(() => {
    const timer = window.setTimeout(preloadPanelViews, PRELOAD_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, []);

  return (
    <section
      data-session-panel-wrapper=""
      className="relative flex h-full min-h-0 flex-col overflow-hidden"
      data-debug-session-key={selectedRouteSessionKey ?? undefined}
      data-debug-session-id={sessionState?.sessionId ?? undefined}
      data-debug-live-session-id={sessionState?.liveSessionId ?? undefined}
      data-debug-event-cursor={sessionState?.lastEventSeq ?? undefined}
      data-debug-connection={sessionState?.connection ?? undefined}
    >
      <WorkspaceToggle views={views} view={view} show={panels.show} />
      {/* The chat always lives in the same panel so opening or closing a
          side panel never remounts it (which would drop composer state). */}
      <ResizablePanelGroup
        direction="horizontal"
        data-session-split={view !== null ? "open" : "closed"}
        className="min-h-0 flex-1 overflow-hidden"
        // It looks for its divider by position, also when something covers it.
        disabled={full}
        onLayoutChanged={(layout) => {
          const width = layout["session-files"];
          if (view !== null && width) setPreferences({ width });
        }}
      >
        <ResizablePanel
          id="session-main"
          // Panel styles its inner wrapper; keep the chat growing to full height.
          className="flex min-h-0 flex-col"
          defaultSize="50%"
          minSize={`${100 - MAX_PANEL}%`}
          inert={view !== null && full}
        >
          {children}
        </ResizablePanel>
        {slide.renderedView !== null ? (
          <PanelColumn slide={slide} open={view !== null} fixed={full}>
            <WorkspacePanel
              panels={panels}
              view={slide.renderedView}
              views={views}
              mobile={mobile}
              workspace={workspace}
              sessionId={routeSessionId ?? sessionState?.sessionId ?? null}
              sessionTitle={route.loadedSessionRecord?.title ?? null}
              tasks={sessionState?.backgroundTasks ?? []}
              chat={chat}
              onKillTask={async (taskId) => {
                await killBackgroundTaskMutation.mutateAsync(taskId);
              }}
              onFocusChat={onFocusChat}
            />
          </PanelColumn>
        ) : null}
      </ResizablePanelGroup>
    </section>
  );
}
