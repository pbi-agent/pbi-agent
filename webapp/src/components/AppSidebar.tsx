import { type ComponentType, type ReactNode, type SVGProps, useRef } from "react";
import {
  ChartNoAxesCombinedIcon,
  MessageSquareDotIcon,
  PanelLeftCloseIcon,
  PanelLeftOpenIcon,
  PlusIcon,
  SettingsIcon,
  SquareKanbanIcon,
} from "lucide-react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { useLastOpenedSessionPath } from "../hooks/useLastOpenedSession";
import { useSettingsDialog } from "../hooks/useSettingsDialog";
import { useSidebarPeekDismiss, useSidebarStore } from "../hooks/useSidebar";
import { AppSessionsContextPanel } from "./AppSessionsContextPanel";
import { NEW_SESSION_SHORTCUT } from "./session/newSessionShortcut";
import { WorkspaceBadge } from "./WorkspaceBadge";
import { Button } from "./ui/button";
import { Kbd } from "./ui/kbd";
import { Separator } from "./ui/separator";
import { Tooltip, TooltipContent, TooltipTrigger } from "./ui/tooltip";
import { cn } from "../lib/utils";

function navItemClassName(collapsed: boolean, isActive: boolean) {
  return cn(
    "group/nav flex items-center gap-2 rounded-md text-sm font-medium text-muted-foreground transition-colors outline-none hover:bg-muted hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50",
    collapsed ? "size-10 shrink-0 justify-center" : "min-h-9 w-full justify-start px-3 py-2",
    isActive && "bg-primary/10 text-primary hover:bg-primary/15 hover:text-primary",
  );
}

type IconType = ComponentType<SVGProps<SVGSVGElement>>;

function sidebarIconClassName(className?: string) {
  return cn("size-5 shrink-0 opacity-80 transition-opacity group-hover/nav:opacity-100 group-data-[active=true]/nav:opacity-100", className);
}

function SidebarSessionsIcon({ className, ...props }: SVGProps<SVGSVGElement>) {
  return <MessageSquareDotIcon {...props} className={sidebarIconClassName(className)} />;
}

function SidebarKanbanIcon({ className, ...props }: SVGProps<SVGSVGElement>) {
  return <SquareKanbanIcon {...props} className={sidebarIconClassName(className)} />;
}

function SidebarDashboardIcon({ className, ...props }: SVGProps<SVGSVGElement>) {
  return <ChartNoAxesCombinedIcon {...props} className={sidebarIconClassName(className)} />;
}

function SidebarSettingsIcon({ className, ...props }: SVGProps<SVGSVGElement>) {
  return <SettingsIcon {...props} className={sidebarIconClassName(className)} />;
}

function SidebarCollapseIcon({ className, ...props }: SVGProps<SVGSVGElement>) {
  return <PanelLeftCloseIcon {...props} className={sidebarIconClassName(className)} />;
}

function SidebarExpandIcon({ className, ...props }: SVGProps<SVGSVGElement>) {
  return <PanelLeftOpenIcon {...props} className={sidebarIconClassName(className)} />;
}

type NavItem = {
  to: string;
  label: string;
  icon: IconType;
};

const appNavItems: NavItem[] = [
  { to: "/sessions", label: "Sessions", icon: SidebarSessionsIcon },
  { to: "/board", label: "Kanban", icon: SidebarKanbanIcon },
  { to: "/dashboard", label: "Dashboard", icon: SidebarDashboardIcon },
];

const APPLE_PLATFORM =
  typeof navigator !== "undefined" && /Mac|iP(hone|ad|od)/.test(navigator.platform);
const TOGGLE_SHORTCUT_HINT = APPLE_PLATFORM ? "⌘B" : "Ctrl+B";
const SETTINGS_SHORTCUT_HINT = APPLE_PLATFORM ? "⌘," : "Ctrl+,";

function isNavItemActive(pathname: string, itemPath: string) {
  if (itemPath === "/sessions") {
    return pathname === itemPath || pathname.startsWith(`${itemPath}/`);
  }
  return pathname === itemPath;
}

export type AppSidebarLayoutProps = {
  children: ReactNode;
  contextPanel?: ReactNode;
};

/**
 * Top-level shell layout: persistent collapsible sidebar + main content area.
 * Used by every primary route (sessions, board, dashboard) so navigation and
 * collapse state stay consistent.
 */
export function AppSidebarLayout({ children, contextPanel }: AppSidebarLayoutProps) {
  const isOpen = useSidebarStore((state) => state.isOpen);
  const close = useSidebarStore((state) => state.close);

  function handleMainClick() {
    if (isOpen) close();
  }

  return (
    <div
      className="relative flex min-h-0 flex-1 overflow-hidden"
      data-sidebar-state={isOpen ? "open" : "collapsed"}
    >
      <AppSidebar contextPanel={contextPanel} />
      <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden" onClick={handleMainClick}>
        {children}
      </div>
    </div>
  );
}

const EXPANDED_WIDTH = "w-70 max-md:w-4/5";
const COLLAPSED_WIDTH = "w-12";

function AppSidebar({ contextPanel }: { contextPanel?: ReactNode }) {
  const isOpen = useSidebarStore((state) => state.isOpen);
  const isPeeking = useSidebarStore((state) => state.isPeeking);
  const isExpanded = isOpen || isPeeking;
  const boundsRef = useRef<HTMLDivElement>(null);
  useSidebarPeekDismiss(boundsRef);
  const resolvedContext = contextPanel ?? <AppSessionsContextPanel />;
  return (
    <>
      {/* Reserves the layout space, so peeking never shifts the page content. */}
      <div
        aria-hidden="true"
        className={cn("shrink-0 transition-all", isOpen ? EXPANDED_WIDTH : COLLAPSED_WIDTH)}
      />
      {/* Final open area: a fast pointer can outrun the opening animation. */}
      <div
        ref={boundsRef}
        data-sidebar-part="open-bounds"
        aria-hidden="true"
        className={cn("pointer-events-none invisible absolute inset-y-0 left-0", EXPANDED_WIDTH)}
      />
      <aside
        id="app-sidebar"
        data-state={isOpen ? "open" : isPeeking ? "peek" : "collapsed"}
        className={cn(
          "absolute inset-y-0 left-0 z-40 flex min-h-0 flex-col overflow-hidden border-r border-border bg-sidebar text-sidebar-foreground transition-all",
          isExpanded ? EXPANDED_WIDTH : COLLAPSED_WIDTH,
          isPeeking && "shadow-lg",
        )}
        aria-label="Application sidebar"
      >
        <AppSidebarHead />
        {!isExpanded ? <CollapsedNewSessionButton /> : null}
        <AppSidebarNav collapsed={!isExpanded} />
        {isExpanded ? (
          <>
            <Separator className="mx-3 w-auto shrink-0" />
            <div className="flex min-h-0 flex-1 flex-col overflow-hidden">{resolvedContext}</div>
          </>
        ) : (
          <div className="flex-1" aria-hidden="true" />
        )}
        <AppSidebarFooter collapsed={!isExpanded} />
      </aside>
    </>
  );
}

function AppSidebarHead() {
  const isOpen = useSidebarStore((state) => state.isOpen);
  const isPeeking = useSidebarStore((state) => state.isPeeking);
  const peek = useSidebarStore((state) => state.peek);
  const toggle = useSidebarStore((state) => state.toggle);
  const toggleLabel = isOpen
    ? "Collapse sidebar"
    : isPeeking ? "Keep sidebar open" : "Expand sidebar";
  return (
    <div
      data-sidebar-part="head"
      className={cn(
        "flex h-12 shrink-0 items-center gap-2 border-b border-border",
        isOpen ? "px-3" : isPeeking ? "pr-3 pl-1" : "justify-center",
      )}
    >
      {isOpen || isPeeking ? (
        <>
          {isOpen ? (
            <div
              data-sidebar-part="brand"
              className="flex w-10 shrink-0 items-center"
              aria-hidden="true"
            >
              <img
                data-sidebar-part="brand-logo"
                className="block size-7 shrink-0 rounded-lg object-cover"
                src="/logo.jpg"
                alt=""
                draggable={false}
              />
            </div>
          ) : null}
          <div
            data-sidebar-part="workspace-slot"
            className="flex min-w-0 flex-1 items-center justify-center overflow-hidden"
          >
            <WorkspaceBadge tooltipSide="right" />
          </div>
        </>
      ) : null}
      {/* During a peek there is no tooltip content to handle pointer dismissal. */}
      <Tooltip disableHoverableContent={isPeeking}>
        <TooltipTrigger asChild>
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            // While peeking, stay under the pointer so a click still pins the sidebar.
            className={cn("group/nav size-10 shrink-0", isPeeking && "order-first")}
            onPointerMove={(event) => {
              if (!isOpen && !isPeeking && event.pointerType !== "touch") peek();
            }}
            onClick={toggle}
            aria-label={toggleLabel}
            aria-expanded={isOpen || isPeeking}
            aria-controls="app-sidebar"
          >
            {isOpen ? (
              <SidebarCollapseIcon aria-hidden="true" />
            ) : (
              <SidebarExpandIcon aria-hidden="true" />
            )}
          </Button>
        </TooltipTrigger>
        {/* While peeking, the tooltip would cover the sidebar's own content. */}
        {isPeeking ? null : (
          <TooltipContent side="right">
            <span>{toggleLabel}</span>
            <Kbd>{TOGGLE_SHORTCUT_HINT}</Kbd>
          </TooltipContent>
        )}
      </Tooltip>
    </div>
  );
}

/** Keeps "New session" reachable while the session list, and its own button, is hidden. */
function CollapsedNewSessionButton() {
  const navigate = useNavigate();
  return (
    <div className="flex shrink-0 justify-center pt-2">
      <Tooltip>
        <TooltipTrigger asChild>
          <Button
            type="button"
            variant="outline"
            size="icon"
            onClick={() => void navigate("/sessions")}
            aria-label="New session"
            aria-keyshortcuts={NEW_SESSION_SHORTCUT}
          >
            <PlusIcon aria-hidden="true" />
          </Button>
        </TooltipTrigger>
        <TooltipContent side="right">
          <span>New session</span>
          <Kbd>{NEW_SESSION_SHORTCUT}</Kbd>
        </TooltipContent>
      </Tooltip>
    </div>
  );
}

function AppSidebarNav({ collapsed }: { collapsed: boolean }) {
  const lastOpenedSessionPath = useLastOpenedSessionPath();
  return (
    <nav
      className={cn(
        "flex shrink-0 flex-col gap-px",
        collapsed ? "items-center py-2" : "px-3 pt-3 pb-2",
      )}
      aria-label="Primary navigation"
    >
      {appNavItems.map((item) => (
        <SidebarNavLink
          key={item.to}
          item={item}
          collapsed={collapsed}
          targetPath={item.to === "/sessions" ? lastOpenedSessionPath : item.to}
        />
      ))}
    </nav>
  );
}

function SidebarNavLink({
  item,
  collapsed,
  targetPath,
}: {
  item: NavItem;
  collapsed: boolean;
  targetPath: string;
}) {
  const Icon = item.icon;
  const { pathname } = useLocation();
  const isActive = isNavItemActive(pathname, item.to);
  const link = (
    <NavLink
      to={targetPath}
      data-collapsed={collapsed || undefined}
      data-active={isActive || undefined}
      className={navItemClassName(collapsed, isActive)}
      aria-label={collapsed ? item.label : undefined}
    >
      <Icon aria-hidden="true" />
      {!collapsed && <span>{item.label}</span>}
    </NavLink>
  );

  if (!collapsed) return link;

  return (
    <Tooltip>
      <TooltipTrigger asChild>{link}</TooltipTrigger>
      <TooltipContent side="right">{item.label}</TooltipContent>
    </Tooltip>
  );
}

function AppSidebarFooter({ collapsed }: { collapsed: boolean }) {
  return (
    <div
      className={cn(
        "flex shrink-0 items-center gap-2",
        collapsed ? "flex-col py-3" : "p-3",
      )}
    >
      <SettingsButton collapsed={collapsed} />
    </div>
  );
}

function SettingsButton({ collapsed }: { collapsed: boolean }) {
  const { openSettings } = useSettingsDialog();
  const restoringFocus = useRef(false);
  const button = (
    <button
      type="button"
      data-collapsed={collapsed || undefined}
      className={navItemClassName(collapsed, false)}
      onClick={(event) => {
        restoringFocus.current = collapsed && document.activeElement === event.currentTarget;
        openSettings();
      }}
      aria-label="Settings"
      aria-keyshortcuts="Control+, Meta+,"
    >
      <SidebarSettingsIcon aria-hidden="true" />
      {!collapsed && (
        <>
          <span className="mr-auto">Settings</span>
          <Kbd>{SETTINGS_SHORTCUT_HINT}</Kbd>
        </>
      )}
    </button>
  );

  if (!collapsed) return button;

  return (
    <Tooltip>
      <TooltipTrigger
        asChild
        onFocus={(event) => {
          // AppShell returns focus on close; skip only Radix's automatic opening.
          if (restoringFocus.current) {
            restoringFocus.current = false;
            event.preventDefault();
          }
        }}
      >
        {button}
      </TooltipTrigger>
      <TooltipContent side="right">Settings <Kbd>{SETTINGS_SHORTCUT_HINT}</Kbd></TooltipContent>
    </Tooltip>
  );
}
