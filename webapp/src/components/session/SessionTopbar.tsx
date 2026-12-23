import {
  ChevronRightIcon,
  HistoryIcon,
  LayersIcon,
  LayoutDashboardIcon,
  ListChecksIcon,
  PanelRightIcon,
  SquareTerminalIcon,
} from "lucide-react";
import { useSidebarStore } from "../../hooks/useSidebar";
import { cn } from "../../lib/utils";
import { TruncatedText } from "../TruncatedText";
import { WorkspaceBadge } from "../WorkspaceBadge";
import { Separator } from "../ui/separator";
import { Toggle } from "../ui/toggle";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";
import { ConnectionBadge } from "./ConnectionBadge";
import { ProfileSelector } from "./ProfileSelector";
import { RunHistory } from "./RunHistory";
import { UsageBar } from "./UsageBar";
import type { useSessionDisplay } from "./useSessionDisplay";
import type { useSessionPanels } from "./useSessionPanels";
import type { useSessionPreferences } from "./useSessionPreferences";
import type { useSessionProfile } from "./useSessionProfile";
import type { SessionRoute } from "./useSessionRoute";
import type { useSessionWorkspace } from "./useSessionWorkspace";

const TOOL_HISTORY_SHORTCUT = "Alt+Shift+H";
const WORKSPACE_EXPLORER_SHORTCUT = "Alt+Shift+E";
const TODO_SHORTCUT = "Alt+Shift+T";
function formatAltShiftShortcut(key: string): string {
  const platform = typeof navigator === "undefined" ? "" : navigator.platform;
  const isMac = /Mac|iP(hone|od|ad)/.test(platform);
  return isMac ? `⌥⇧${key.toUpperCase()}` : `Alt+Shift+${key.toUpperCase()}`;
}

const CHANGE_DOT_CLASS =
  "pointer-events-none absolute top-1 right-1 size-2 rounded-full bg-primary ring-2 ring-background";

type SessionTopbarProps = {
  route: SessionRoute;
  panels: ReturnType<typeof useSessionPanels>;
  preferences: ReturnType<typeof useSessionPreferences>;
  profile: ReturnType<typeof useSessionProfile>;
  workspace: ReturnType<typeof useSessionWorkspace>;
  display: ReturnType<typeof useSessionDisplay>;
  composerInputEnabled: boolean;
};

function BehaviorControls({ interactiveMode, setInteractiveMode, includeToolHistory, setIncludeToolHistory }: SessionTopbarProps["preferences"]) {
  const toolHistoryShortcutLabel = formatAltShiftShortcut("H");
  return (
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
  );
}

function WorkspaceControls({ route, panels, workspace }: Pick<SessionTopbarProps, "route" | "panels" | "workspace">) {
  const { isSubAgentRoute, sessionState } = route;
  const { fileTreeOpen, setFileTreeOpen, setSidePanel, todoPanelOpen, backgroundPanelOpen, terminalPanelOpen } = panels;
  const { changedFiles, todoFilePaths, showTodoChangeDot } = workspace;
  const workspaceExplorerShortcutLabel = formatAltShiftShortcut("E");
  const todoShortcutLabel = formatAltShiftShortcut("T");
  const changedWorkspaceFileCount = changedFiles.length;
  const showWorkspaceFileTreeChangeDot = !fileTreeOpen && changedWorkspaceFileCount > 0;
  const changedWorkspaceFileLabel =
    changedWorkspaceFileCount === 1 ? "changed file" : "changed files";
  const workspaceExplorerTooltip = fileTreeOpen
    ? `Workspace explorer open. ${workspaceExplorerShortcutLabel} to close.`
    : showWorkspaceFileTreeChangeDot
      ? `Workspace explorer closed. ${changedWorkspaceFileCount} ${changedWorkspaceFileLabel}. `
        + `${workspaceExplorerShortcutLabel} to open.`
      : `Workspace explorer closed. Show workspace files. ${workspaceExplorerShortcutLabel} to open.`;

  const runningBackgroundTaskCount = (sessionState?.backgroundTasks ?? [])
    .filter((task) => task.status === "running" && task.mode !== "foreground").length;

  return (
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
  );
}

function sessionTitle(
  { isSubAgentRoute, loadedSessionRecord, routeSubAgentId }: SessionRoute,
  { selectedSubAgent }: SessionTopbarProps["display"],
) {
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

  return { topbarSessionTitle, topbarTitleTransitionKey };
}

export function SessionTopbar({
  route, panels, preferences, profile, workspace, display, composerInputEnabled,
}: SessionTopbarProps) {
  const { routeSessionId, isSubAgentRoute, sessionState } = route;
  const { selectedProfileId, modelProfiles, profileSelectorDisabled, handleProfileChange } = profile;
  const { displayedUsage } = display;
  const { branchIndicator } = workspace;
  const { topbarSessionTitle, topbarTitleTransitionKey } = sessionTitle(route, display);
  const isSidebarOpen = useSidebarStore((state) => state.isOpen);
  const rawConnection = sessionState?.connection ?? "disconnected";
  const topbarConnection = composerInputEnabled && (rawConnection === "disconnected" || rawConnection === "connecting")
    ? "ready"
    : rawConnection;
  const headerBranch = branchIndicator && (
    <div className={cn("min-w-0 max-w-40", isSubAgentRoute ? "flex" : "hidden @5xl/chat:flex")}>
      {branchIndicator}
    </div>
  );
  return (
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
          isLoading={profile.isLoading}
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
        {!isSubAgentRoute ? <BehaviorControls {...preferences} /> : null}
        <WorkspaceControls route={route} panels={panels} workspace={workspace} />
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
  );
}
