import { FolderTreeIcon, LayersIcon, ListChecksIcon, SquareTerminalIcon, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { useSidebarStore } from "../../hooks/useSidebar";
import { WorkspaceBadge } from "../WorkspaceBadge";
import { Kbd } from "../ui/kbd";
import { StatusLine, StatusLineGroup, StatusLineItem } from "../ui/status-line";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";
import { ConnectionBadge } from "./ConnectionBadge";
import { ProfileSelector } from "./ProfileSelector";
import { RunHistory } from "./RunHistory";
import { WorkspaceChanges } from "./WorkspaceChanges";
import { altShiftShortcut } from "./sessionShortcuts";
import type { useSessionDisplay } from "./useSessionDisplay";
import type { useSessionPanels } from "./useSessionPanels";
import type { useSessionPreferences } from "./useSessionPreferences";
import type { useSessionProfile } from "./useSessionProfile";
import type { SessionRoute } from "./useSessionRoute";
import type { useSessionWorkspace } from "./useSessionWorkspace";
import { useTodoProgress } from "./useTodoProgress";

type SessionStatusLineProps = {
  route: SessionRoute;
  panels: ReturnType<typeof useSessionPanels>;
  preferences: ReturnType<typeof useSessionPreferences>;
  profile: ReturnType<typeof useSessionProfile>;
  workspace: ReturnType<typeof useSessionWorkspace>;
  display: ReturnType<typeof useSessionDisplay>;
  composerInputEnabled: boolean;
};

/** Opens one side panel, and shows what is worth knowing about it while it is closed. */
function PanelToggle({ control, name, label, icon: Icon, hint, shortcut, open, onOpenChange, panelId, children }: {
  control: string;
  name: string;
  label: string;
  icon: LucideIcon;
  hint: string;
  shortcut?: ReturnType<typeof altShiftShortcut>;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  panelId: string;
  children?: ReactNode;
}) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <StatusLineItem
          data-status-control={control}
          aria-label={`${open ? "Close" : "Open"} ${name}`}
          aria-pressed={open}
          aria-expanded={open}
          aria-controls={panelId}
          aria-keyshortcuts={shortcut?.keys}
          onClick={() => onOpenChange(!open)}
        >
          <Icon aria-hidden="true" className="@3xl/chat:hidden" />
          <span className="hidden @3xl/chat:inline">{label}</span>
          {children}
        </StatusLineItem>
      </TooltipTrigger>
      <TooltipContent side="top">
        <span>{hint}</span>
        {shortcut ? <Kbd>{shortcut.hint}</Kbd> : null}
      </TooltipContent>
    </Tooltip>
  );
}

function PanelToggles({ route, panels, workspace }: Pick<SessionStatusLineProps, "route" | "panels" | "workspace">) {
  const { fileTreeOpen, setFileTreeOpen, setSidePanel, todoPanelOpen, backgroundPanelOpen, terminalPanelOpen } = panels;
  const { todoFilePaths, workspaceQueryKey, treeUpdatedAt } = workspace;
  const todo = useTodoProgress(todoFilePaths[0] ?? null, workspaceQueryKey, treeUpdatedAt);
  const runningTasks = (route.sessionState?.backgroundTasks ?? [])
    .filter((task) => task.status === "running").length;
  return (
    <StatusLineGroup aria-label="Workspace views">
      <PanelToggle
        control="file-tree"
        name="workspace explorer"
        label="Files"
        icon={FolderTreeIcon}
        hint="Workspace files"
        shortcut={altShiftShortcut("E")}
        open={fileTreeOpen}
        onOpenChange={setFileTreeOpen}
        panelId="workspace-file-tree-panel"
      />
      <PanelToggle
        control="terminal"
        name="terminal"
        label="Terminal"
        icon={SquareTerminalIcon}
        hint="Terminal"
        open={terminalPanelOpen}
        onOpenChange={(open) => setSidePanel(open ? "terminal" : null)}
        panelId="terminal-panel"
      />
      {!route.isSubAgentRoute ? (
        <PanelToggle
          control="background-tasks"
          name="background tasks"
          label="Tasks"
          icon={LayersIcon}
          hint={runningTasks > 0 ? `Background tasks: ${runningTasks} running` : "Background tasks"}
          open={backgroundPanelOpen}
          onOpenChange={(open) => setSidePanel(open ? "background" : null)}
          panelId="background-tasks-panel"
        >
          {runningTasks > 0 ? (
            <span data-readout="" className="inline-flex items-center gap-1 text-primary tabular-nums">
              <span className="size-1.5 rounded-full bg-current motion-safe:animate-pulse" />
              {runningTasks}
            </span>
          ) : null}
        </PanelToggle>
      ) : null}
      {todoFilePaths.length > 0 ? (
        <PanelToggle
          control="todo"
          name="Todo"
          label="Todo"
          icon={ListChecksIcon}
          hint={todo ? `Todo: ${todo.done} of ${todo.total} done` : "Todo"}
          shortcut={altShiftShortcut("T")}
          open={todoPanelOpen}
          onOpenChange={(open) => setSidePanel(open ? "todo" : null)}
          panelId="todo-panel"
        >
          {todo ? <span data-readout="" className="hidden tabular-nums opacity-80 @md/chat:inline">{todo.done}/{todo.total}</span> : null}
        </PanelToggle>
      ) : null}
    </StatusLineGroup>
  );
}

/**
 * The line under the prompt: where the agent works, the panels of that
 * workspace, and how the next turn runs.
 */
export function SessionStatusLine({
  route, panels, preferences, profile, workspace, display, composerInputEnabled,
}: SessionStatusLineProps) {
  const { routeSessionId, isSubAgentRoute, sessionState } = route;
  const isSidebarOpen = useSidebarStore((state) => state.isOpen);
  const rawConnection = sessionState?.connection ?? "disconnected";
  const connection = composerInputEnabled && (rawConnection === "disconnected" || rawConnection === "connecting")
    ? "ready"
    : rawConnection;
  return (
    <StatusLine data-session-status-line="" className="mt-1 flex-wrap">
      <StatusLineGroup aria-label="Workspace">
        <ConnectionBadge connection={connection} />
        {!isSidebarOpen ? (
          <div data-status-workspace="" className="hidden min-w-0 pl-2 @3xl/chat:flex" aria-label="Current workspace">
            <WorkspaceBadge variant="text" tooltipSide="top" className="max-w-48" />
          </div>
        ) : null}
        {workspace.branchIndicator ? (
          <div className="flex max-w-28 min-w-0 pl-2 @3xl/chat:max-w-40">{workspace.branchIndicator}</div>
        ) : null}
        <WorkspaceChanges
          files={workspace.changedFiles}
          onReview={(path) => panels.setSidePanel({
            path, lines: null, workspaceKey: workspace.workspaceQueryKey, mode: "diff",
          })}
        />
      </StatusLineGroup>
      <PanelToggles route={route} panels={panels} workspace={workspace} />
      <StatusLineGroup aria-label="Run settings" className="ml-auto">
        <RunHistory
          key={isSubAgentRoute ? "sub-agent" : routeSessionId}
          sessionId={isSubAgentRoute ? null : routeSessionId ?? null}
          compactThreshold={sessionState?.runtime?.compact_threshold ?? null}
          usage={display.displayedUsage}
        />
        <ProfileSelector
          selectedProfileId={profile.selectedProfileId}
          modelProfiles={profile.modelProfiles}
          isLoading={profile.isLoading}
          disabled={profile.profileSelectorDisabled}
          onChange={(id) => {
            void profile.handleProfileChange(id);
          }}
          behavior={isSubAgentRoute ? undefined : preferences}
        />
      </StatusLineGroup>
    </StatusLine>
  );
}
