import { PanelRightIcon } from "lucide-react";
import { Fragment, type ReactNode } from "react";
import { useSidebarStore } from "../../hooks/useSidebar";
import { WorkspaceBadge } from "../WorkspaceBadge";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "../ui/dropdown-menu";
import { Kbd } from "../ui/kbd";
import { StatusLine, StatusLineGroup, StatusLineItem } from "../ui/status-line";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";
import { BasePicker } from "./BasePicker";
import { ConnectionBadge } from "./ConnectionBadge";
import { PlacePicker, WorktreeMark } from "./PlacePicker";
import { fitRow } from "./fitRow";
import { ProfileSelector } from "./ProfileSelector";
import { RunHistory } from "./RunHistory";
import { BranchSwitcher } from "../workspace/BranchSwitcher";
import { PANEL_VIEWS, panelShortcut } from "../workspace/panelViews";
import type { NewSessionPlace } from "./useNewSessionPlace";
import type { useSessionDisplay } from "./useSessionDisplay";
import type { PanelView, useSessionPanels } from "./useSessionPanels";
import type { useSessionPreferences } from "./useSessionPreferences";
import type { useSessionProfile } from "./useSessionProfile";
import type { SessionRoute } from "./useSessionRoute";
import type { useSessionWorkspace } from "./useSessionWorkspace";
import { useTodoProgress } from "./useTodoProgress";

type SessionStatusLineProps = {
  route: SessionRoute;
  panels: ReturnType<typeof useSessionPanels>;
  /** Views that this workspace has. */
  views: readonly PanelView[];
  /** Where the next session works. */
  place: NewSessionPlace;
  preferences: ReturnType<typeof useSessionPreferences>;
  profile: ReturnType<typeof useSessionProfile>;
  workspace: ReturnType<typeof useSessionWorkspace>;
  display: ReturnType<typeof useSessionDisplay>;
  composerInputEnabled: boolean;
  focusComposer: () => void;
};

/** Opens one view of the workspace panel, and shows what is worth knowing about it while it is closed. */
function ViewToggle({ view, hint = PANEL_VIEWS[view].hint, onOpen, children }: {
  view: PanelView;
  hint?: string;
  onOpen: (view: PanelView) => void;
  children?: ReactNode;
}) {
  const { label, icon: Icon } = PANEL_VIEWS[view];
  const shortcut = panelShortcut(view);
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <StatusLineItem
          data-status-control={view}
          aria-label={`Open ${label}`}
          aria-controls="workspace-panel"
          aria-expanded={false}
          aria-keyshortcuts={shortcut.keys}
          onClick={() => onOpen(view)}
        >
          <Icon aria-hidden="true" data-instead="3" />
          <span data-drop="3">{label}</span>
          {children}
        </StatusLineItem>
      </TooltipTrigger>
      <TooltipContent side="top">
        <span>{hint}</span>
        <Kbd>{shortcut.hint}</Kbd>
      </TooltipContent>
    </Tooltip>
  );
}

type ViewEntry = { view: PanelView; hint?: string; readout?: ReactNode };

/** All views behind one button, for when there is no room for one each. */
function ViewsMenu({ entries, onOpen }: { entries: ViewEntry[]; onOpen: (view: PanelView) => void }) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <StatusLineItem data-instead="7" aria-label="Open a view" title="Open a view">
          <PanelRightIcon aria-hidden="true" />
          {entries.map(({ view, readout }) => (view === "tasks" ? <Fragment key={view}>{readout}</Fragment> : null))}
        </StatusLineItem>
      </DropdownMenuTrigger>
      <DropdownMenuContent side="top" align="end" className="w-56">
        {entries.map(({ view, readout }) => {
          const { label, icon: Icon } = PANEL_VIEWS[view];
          return (
            <DropdownMenuItem key={view} onSelect={() => onOpen(view)}>
              <Icon aria-hidden="true" />
              <span className="flex-1">{label}</span>
              {readout}
              <Kbd>{panelShortcut(view).hint}</Kbd>
            </DropdownMenuItem>
          );
        })}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** Ways into the workspace panel. Once it is open they fold away, because the panel has them as tabs. */
function ViewToggles({ route, panels, views, workspace }: Pick<SessionStatusLineProps, "route" | "panels" | "views" | "workspace">) {
  const { todoFilePaths, workspaceQueryKey, treeUpdatedAt } = workspace;
  const todo = useTodoProgress(todoFilePaths[0] ?? null, workspaceQueryKey, treeUpdatedAt);
  const runningTasks = (route.sessionState?.backgroundTasks ?? [])
    .filter((task) => task.status === "running").length;
  const open = panels.view !== null;
  const entries: ViewEntry[] = [
    { view: "files" },
    { view: "terminal" },
    {
      view: "tasks",
      hint: runningTasks > 0 ? `Background tasks: ${runningTasks} running` : undefined,
      readout: runningTasks > 0 ? (
        <span data-readout="" className="inline-flex items-center gap-1 text-primary tabular-nums">
          <span className="size-1.5 rounded-full bg-current motion-safe:animate-pulse" />
          {runningTasks}
        </span>
      ) : null,
    },
    {
      view: "todo",
      hint: todo ? `Todo: ${todo.done} of ${todo.total} done` : undefined,
      readout: todo ? <span data-readout="" className="tabular-nums opacity-80">{todo.done}/{todo.total}</span> : null,
    },
  ];
  const shown = entries.filter(({ view }) => views.includes(view));
  return (
    <div data-slot="status-fold" data-shown={open ? undefined : ""} inert={open}>
      <StatusLineGroup aria-label="Workspace views">
        <div data-drop="7" className="contents">
          {shown.map(({ view, hint, readout }) => (
            <ViewToggle key={view} view={view} hint={hint} onOpen={panels.show}>{readout}</ViewToggle>
          ))}
        </div>
        <ViewsMenu entries={shown} onOpen={panels.show} />
      </StatusLineGroup>
    </div>
  );
}

/** Number of changed files. Opens them all in one scroll. */
function ChangesToggle({ count, panels }: { count: number; panels: SessionStatusLineProps["panels"] }) {
  if (!count) return null;
  const open = panels.view === "changes";
  const shortcut = panelShortcut("changes");
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <StatusLineItem
          data-status-control="changes"
          aria-label={`${count === 1 ? "1 changed file" : `${count} changed files`}`}
          aria-controls="workspace-panel"
          aria-pressed={open}
          aria-keyshortcuts={shortcut.keys}
          onClick={() => panels.toggle("changes")}
        >
          <span className="text-usage-amber tabular-nums">±{count}</span>
        </StatusLineItem>
      </TooltipTrigger>
      <TooltipContent side="top">
        <span>{count === 1 ? "Review 1 changed file" : `Review ${count} changed files`}</span>
        <Kbd>{shortcut.hint}</Kbd>
      </TooltipContent>
    </Tooltip>
  );
}

/** Which folder and branch the agent works on, and what is changed there. */
function WorkPlace({ place: work, workspace, panels, focusComposer }: Pick<SessionStatusLineProps, "place" | "workspace" | "panels" | "focusComposer">) {
  const { available, place } = work;
  const picker = available ? <PlacePicker place={work} projectKey={workspace.projectKey} onDone={focusComposer} /> : null;
  // The branch and the changes of the project folder stay out of a new worktree.
  if (place.kind === "new") {
    return <>{picker}<div data-crop="branch" className="flex min-w-0"><BasePicker place={work} base={place.base} workspace={workspace} onDone={focusComposer} /></div></>;
  }
  return (
    <>
      {picker ?? (workspace.worktree ? <WorktreeMark path={workspace.worktree} /> : null)}
      <div data-crop="branch" className="flex min-w-0 empty:hidden"><BranchSwitcher workspace={workspace} place="chat" /></div>
      <ChangesToggle count={workspace.changedFiles.length} panels={panels} />
    </>
  );
}

/**
 * The line under the prompt: where the agent works, the panels of that
 * workspace, and how the next turn runs.
 */
export function SessionStatusLine({
  route, panels, views, place, preferences, profile, workspace, display, composerInputEnabled, focusComposer,
}: SessionStatusLineProps) {
  const { routeSessionId, isSubAgentRoute, sessionState } = route;
  const isSidebarOpen = useSidebarStore((state) => state.isOpen);
  const rawConnection = sessionState?.connection ?? "disconnected";
  const connection = composerInputEnabled && (rawConnection === "disconnected" || rawConnection === "connecting")
    ? "ready"
    : rawConnection;
  return (
    <StatusLine ref={fitRow} data-session-status-line="" data-fit-row="" className="mt-1">
      <StatusLineGroup aria-label="Workspace">
        <ConnectionBadge connection={connection} />
        {!isSidebarOpen ? (
          <div data-status-workspace="" data-drop="1" className="flex min-w-0 pl-2" aria-label="Current workspace">
            <WorkspaceBadge variant="text" tooltipSide="top" className="max-w-48" />
          </div>
        ) : null}
        <WorkPlace place={place} workspace={workspace} panels={panels} focusComposer={focusComposer} />
      </StatusLineGroup>
      <ViewToggles route={route} panels={panels} views={views} workspace={workspace} />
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
