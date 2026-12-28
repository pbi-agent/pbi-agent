import { useTranslation } from "react-i18next";
import { ArrowLeftIcon, Maximize2Icon, Minimize2Icon, PanelRightCloseIcon } from "lucide-react";
import { Activity, Suspense, useContext, useRef, useState, type ReactNode } from "react";
import { flushSync } from "react-dom";
import { cn } from "@/lib/utils";
import { morph } from "@/lib/morph";
import { SCROLLER_ATTRIBUTE } from "@/lib/nearViewport";
import { preloadable } from "@/lib/preloadable";
import type { BackgroundTask } from "../../types";
import { BackgroundTasksPanel } from "../session/BackgroundTasksPanel";
import { TodoPanel } from "../session/TodoPanel";
import { SessionActionsContext } from "../session/sessionActions";
import { altShiftShortcut } from "../session/sessionShortcuts";
import type { PanelView, useSessionPanels } from "../session/useSessionPanels";
import type { useSessionWorkspace } from "../session/useSessionWorkspace";
import { useTodoProgress } from "../session/useTodoProgress";
import { PanelTab, PanelTabContent, PanelTabs, PanelTabsList } from "../ui/panel-tabs";
import { PulseGrid } from "../ui/pulse-grid";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";
import { Kbd } from "../ui/kbd";
import { LoadingLines, PanelAction, PanelStatus, PanelWell } from "./PanelParts";
import { PanelWidth } from "./PanelSplit";
import { isInWorkspacePanel, PANEL_ATTRIBUTE } from "./claimFocus";
import { holdInPlace, readingPlace } from "./holdInPlace";
import { PanelKeys } from "./panelKeys";
import { FULL_MODE_KEY, PANEL_VIEWS, panelShortcut } from "./panelViews";
import { useElementWidth } from "./useElementWidth";
import { usePanelKeyboard } from "./usePanelKeyboard";

const FilesView = preloadable(() => import("./FilesView").then((module) => module.FilesView));
const ChangesView = preloadable(() => import("./ChangesView").then((module) => module.ChangesView));
const TerminalPanel = preloadable(() => import("../terminal/TerminalPanel").then((module) => module.TerminalPanel));

/** Fetches the larger views ahead of time, so the first opening does not wait for them. */
export function preloadPanelViews(): void {
  void Promise.allSettled([FilesView, ChangesView, TerminalPanel].map((view) => view.preload()));
}

type SessionWorkspace = ReturnType<typeof useSessionWorkspace>;
type SessionPanels = ReturnType<typeof useSessionPanels>;

export type ChatState = {
  /** The agent is working. */
  active: boolean;
  /** The agent waits for an answer. */
  asking: boolean;
};

/** Number next to a tab: what is worth knowing without opening it. */
function TabReadout({ view, workspace, tasks }: { view: PanelView; workspace: SessionWorkspace; tasks: BackgroundTask[] }) {
  const { todoFilePaths, workspaceQueryKey, treeUpdatedAt, changedFiles } = workspace;
  const todo = useTodoProgress(todoFilePaths[0] ?? null, workspaceQueryKey, treeUpdatedAt);
  const running = tasks.filter((task) => task.status === "running").length;
  if (view === "changes" && changedFiles.length) {
    return <span data-readout="" className="text-usage-amber tabular-nums">{changedFiles.length}</span>;
  }
  if (view === "todo" && todo) return <span data-readout="" className="tabular-nums opacity-80">{todo.done}/{todo.total}</span>;
  if (view === "tasks" && running) {
    return (
      <span data-readout="" className="inline-flex items-center gap-1 text-primary tabular-nums">
        <span className="size-1.5 rounded-full bg-current motion-safe:animate-pulse" />
        {running}
      </span>
    );
  }
  return null;
}

function ViewTab({ view, ...readout }: { view: PanelView; workspace: SessionWorkspace; tasks: BackgroundTask[] }) {
  const { label, hint, icon: Icon } = PANEL_VIEWS[view];
  const shortcut = panelShortcut(view);
  return (
    <Tooltip>
      {/* A tab keeps its own state attribute, which a tooltip trigger would replace. */}
      <TooltipTrigger asChild>
        <span className="flex shrink-0">
          <PanelTab value={view} aria-label={label} aria-keyshortcuts={shortcut.keys} data-panel-tab={view}>
            <Icon aria-hidden="true" className="@lg/panel:hidden" />
            <span className="hidden @lg/panel:inline">{label}</span>
            <TabReadout view={view} {...readout} />
          </PanelTab>
        </span>
      </TooltipTrigger>
      <TooltipContent side="bottom">
        <span>{hint}</span>
        <Kbd>{shortcut.hint}</Kbd>
      </TooltipContent>
    </Tooltip>
  );
}

/** In full mode the chat is out of sight, so this tells what it is doing. */
function BackToChat({ chat, onClick }: { chat: ChatState; onClick: () => void }) {
  const { t: msg } = useTranslation("ui");
  return (
    <PanelAction className="h-6.5" icon={ArrowLeftIcon} label={chat.asking ? msg("workspace.backToChatTheAgentHasA") : msg("workspace.backToChat")} shortcut="Esc" side="bottom" onClick={onClick}>
      <span>{msg("common.chat")}</span>
      {chat.asking ? <span className="size-1.5 rounded-full bg-usage-amber" /> : chat.active ? <span className="text-primary"><PulseGrid /></span> : null}
    </PanelAction>
  );
}

/** Views that were opened stay in place, with their scroll position and open file. */
function PanelViews({ view, views, children }: { view: PanelView; views: PanelView[]; children: (view: PanelView) => ReactNode }) {
  const { t: msg } = useTranslation("ui");
  const [visited, setVisited] = useState<ReadonlySet<PanelView>>(() => new Set([view]));
  if (!visited.has(view)) setVisited(new Set([...visited, view]));
  return views.filter((id) => visited.has(id)).map((id) => {
    const content = (
      <Suspense fallback={<><PanelWell><LoadingLines label={msg("workspace.loading", { value0: PANEL_VIEWS[id].label })} /></PanelWell><PanelStatus /></>}>
        {children(id)}
      </Suspense>
    );
    return (
      <PanelTabContent key={id} value={id} forceMount hidden={id !== view} tabIndex={-1} aria-label={PANEL_VIEWS[id].label}>
        {/* The terminal stays connected in the background. */}
        {id === "terminal" ? content : <Activity mode={id === view ? "visible" : "hidden"}>{content}</Activity>}
      </PanelTabContent>
    );
  });
}

/**
 * The workspace next to the chat: files, changes, todo, tasks and terminal in
 * one frame. It can cover the whole window; Escape goes one step back.
 */
export function WorkspacePanel({ panels, view, views, mobile, workspace, sessionId, sessionTitle, tasks, chat, onKillTask, onFocusChat }: {
  panels: SessionPanels;
  /** The view in front. It stays while the panel slides away. */
  view: PanelView;
  views: PanelView[];
  /** Always covers the window, since a phone has no room for two. */
  mobile: boolean;
  workspace: SessionWorkspace;
  sessionId: string | null;
  sessionTitle: string | null;
  tasks: BackgroundTask[];
  chat: ChatState;
  onKillTask: (taskId: string) => Promise<void>;
  onFocusChat: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  const ref = useRef<HTMLElement>(null);
  const { reveal, show, close, setFull } = panels;
  const full = panels.full || mobile;
  const width = useElementWidth(ref);
  const { workspaceQueryKey, todoFilePaths } = workspace;
  const suggest = useContext(SessionActionsContext)?.suggest;

  const changeFull = (next: boolean, focus?: () => void) => {
    const page = ref.current?.querySelector<HTMLElement>(`[${SCROLLER_ATTRIBUTE}]`) ?? null;
    morph(ref.current, () => {
      holdInPlace(page, readingPlace(page));
      flushSync(() => setFull(next));
      if (focus) focus();
      // The button that was pressed may be gone.
      else if (!isInWorkspacePanel(document.activeElement)) ref.current?.focus({ preventScroll: true });
    });
  };
  const keys = usePanelKeyboard({
    full,
    onBack: () => (panels.full && !mobile ? changeFull(false) : close()),
    onFull: mobile ? undefined : () => changeFull(!panels.full),
    keys: mobile ? {} : { f: () => changeFull(!panels.full) },
  });

  const content: Record<PanelView, () => ReactNode> = {
    files: () => <FilesView workspaceKey={workspaceQueryKey} reveal={reveal} onReview={() => show("changes")} />,
    changes: () => (
      <ChangesView
        workspace={workspace}
        reveal={reveal}
        sessionId={sessionId}
        sessionTitle={sessionTitle}
        agentActive={chat.active}
        covering={full}
        onOpenTerminal={() => show("terminal")}
        onAskAgent={(text) => {
          suggest?.(text);
          if (mobile) close();
          else if (panels.full) changeFull(false, onFocusChat);
          else onFocusChat();
        }}
      />
    ),
    todo: () => <TodoPanel paths={todoFilePaths} workspaceKey={workspaceQueryKey} step={panels.todoStep} onStepShown={panels.clearTodoStep} />,
    tasks: () => <BackgroundTasksPanel sessionId={sessionId} tasks={tasks} onKill={onKillTask} />,
    terminal: () => <TerminalPanel key={workspace.workspaceQueryKey} folder={workspace.workspaceQueryKey} active={view === "terminal"} />,
  };

  return (
    <aside
      ref={ref}
      id="workspace-panel"
      aria-label={msg("workspace.workspacePanel")}
      {...{ [PANEL_ATTRIBUTE]: full ? "full" : "beside" }}
      tabIndex={-1}
      className={cn(
        "@container/panel flex flex-col border bg-sidebar p-1 outline-none",
        full ? "fixed inset-0 z-45 border-transparent" : "size-full rounded-xl",
      )}
    >
      <PanelTabs
        key={workspaceQueryKey}
        value={view}
        onValueChange={(next) => show(next as PanelView)}
        // Views take the focus once they are chosen, so arrow keys only move between the tabs.
        activationMode="manual"
      >
        <header
          data-panel-header=""
          className="-mt-0.5 flex h-7.5 shrink-0 items-start gap-2 pr-0.5"
          onDoubleClick={(event) => {
            if (event.target === event.currentTarget && !mobile) changeFull(!panels.full);
          }}
        >
          {full ? <BackToChat chat={chat} onClick={() => (mobile ? close() : changeFull(false, onFocusChat))} /> : null}
          <PanelTabsList aria-label={msg("workspace.workspacePanel")}>
            {views.map((id) => <ViewTab key={id} view={id} workspace={workspace} tasks={tasks} />)}
          </PanelTabsList>
          <span className="ml-auto flex items-center gap-0.5">
            {mobile ? null : (
              <PanelAction
                icon={panels.full ? Minimize2Icon : Maximize2Icon}
                label={panels.full ? msg("workspace.leaveFullMode") : msg("workspace.fullMode")}
                shortcut={view === "terminal" ? altShiftShortcut(FULL_MODE_KEY).hint : FULL_MODE_KEY}
                side="bottom"
                aria-pressed={panels.full}
                onClick={() => changeFull(!panels.full)}
              />
            )}
            <PanelAction icon={PanelRightCloseIcon} label={msg("workspace.closePanel")} shortcut={panels.full ? undefined : "Esc"} side="bottom" onClick={close} />
          </span>
        </header>
        <PanelWidth value={width}>
          <PanelKeys value={keys}>
            <PanelViews view={view} views={views}>{(id) => content[id]()}</PanelViews>
          </PanelKeys>
        </PanelWidth>
      </PanelTabs>
    </aside>
  );
}
