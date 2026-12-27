import { useTranslation } from "react-i18next";
import { type ComponentType, type ReactNode, type SVGProps, useRef } from "react";
import {
  CalendarClockIcon,
  ChartNoAxesCombinedIcon,
  MessageSquareDotIcon,
  PanelLeftCloseIcon,
  PanelLeftOpenIcon,
  SettingsIcon,
  SquareKanbanIcon,
} from "lucide-react";
import { NavLink, useLocation } from "react-router-dom";
import { useLastOpenedSessionPath } from "../hooks/useLastOpenedSession";
import { useSettingsDialog } from "../hooks/useSettingsDialog";
import { useSidebarCover, useSidebarPeekDismiss, useSidebarStore } from "../hooks/useSidebar";
import { AppSessionsContextPanel } from "./AppSessionsContextPanel";
import { WorkspaceBadge } from "./WorkspaceBadge";
import { useUnseenFailures } from "./schedules/useSchedules";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Kbd } from "./ui/kbd";
import { Separator } from "./ui/separator";
import { Tooltip, TooltipContent, TooltipTrigger } from "./ui/tooltip";
import { cn } from "../lib/utils";

function navItemClassName(isActive: boolean) {
  return cn(
    "group/nav flex min-h-9 w-full items-center justify-start gap-2 rounded-md px-3 py-2 text-sm font-medium text-muted-foreground transition-colors outline-none hover:bg-hover hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50",
    isActive && "bg-primary/10 text-primary hover:bg-primary/20 hover:text-primary",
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

function SidebarSchedulesIcon({ className, ...props }: SVGProps<SVGSVGElement>) {
  return <CalendarClockIcon {...props} className={sidebarIconClassName(className)} />;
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
  labelKey: "sessions" | "board" | "schedules" | "dashboard";
  icon: IconType;
  /** Shown at the end of the entry when something there needs a look. */
  marker?: ComponentType;
};

function UnseenFailures() {
  const { t } = useTranslation();
  const count = useUnseenFailures();
  if (count === 0) return null;
  return (
    <Badge variant="failed" size="meta" className="ml-auto">
      <span className="sr-only">{t("failed", { count })}</span>
      <span aria-hidden="true">{count}</span>
    </Badge>
  );
}

const appNavItems: NavItem[] = [
  { to: "/sessions", labelKey: "sessions", icon: SidebarSessionsIcon },
  { to: "/board", labelKey: "board", icon: SidebarKanbanIcon },
  { to: "/schedules", labelKey: "schedules", icon: SidebarSchedulesIcon, marker: UnseenFailures },
  { to: "/dashboard", labelKey: "dashboard", icon: SidebarDashboardIcon },
];

const APPLE_PLATFORM =
  typeof navigator !== "undefined" && /Mac|iP(hone|ad|od)/.test(navigator.platform);
const TOGGLE_SHORTCUT_HINT = APPLE_PLATFORM ? "⌘B" : "Ctrl+B";
const SETTINGS_SHORTCUT_HINT = APPLE_PLATFORM ? "⌘," : "Ctrl+,";

function isNavItemActive(pathname: string, itemPath: string) {
  return pathname === itemPath || pathname.startsWith(`${itemPath}/`);
}

export type AppSidebarLayoutProps = {
  children: ReactNode;
  contextPanel?: ReactNode;
};

/**
 * Top-level shell layout: persistent collapsible sidebar + main content area.
 * Mounted once around every primary route (sessions, board, dashboard), so it
 * keeps its state and animations while navigating.
 */
export function AppSidebarLayout({ children, contextPanel }: AppSidebarLayoutProps) {
  const isOpen = useSidebarStore((state) => state.isOpen);
  const close = useSidebarStore((state) => state.close);
  const isCovered = useSidebarCover(useLocation().key);

  function handleMainClick() {
    if (isOpen) close();
  }

  return (
    <div
      className="relative flex min-h-0 flex-1 overflow-hidden"
      data-sidebar-state={isOpen ? "open" : "collapsed"}
    >
      <AppSidebar contextPanel={contextPanel} />
      <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden" inert={isCovered} onClick={handleMainClick}>
        {children}
      </div>
    </div>
  );
}

const EXPANDED_WIDTH = "w-(--sidebar-width)";
const COLLAPSED_WIDTH = "w-12";
/** Shared, so the sidebar edge, page content and header parts move as one. */
const SIDEBAR_MOTION = "transition-all duration-300 ease-out motion-reduce:transition-none";

function AppSidebar({ contextPanel }: { contextPanel?: ReactNode }) {
  const { t } = useTranslation();
  const isOpen = useSidebarStore((state) => state.isOpen);
  const isPeeking = useSidebarStore((state) => state.isPeeking);
  const isExpanded = isOpen || isPeeking;
  const boundsRef = useRef<HTMLDivElement>(null);
  useSidebarPeekDismiss(boundsRef);
  const resolvedContext = contextPanel ?? <AppSessionsContextPanel />;
  return (
    <>
      {/* Only a pinned sidebar takes layout space, unless it covers the page; peeking never shifts the page content. */}
      <div
        aria-hidden="true"
        className={cn("shrink-0", SIDEBAR_MOTION, isOpen ? cn(EXPANDED_WIDTH, "max-sm:w-0") : "w-0")}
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
          "absolute inset-y-0 left-0 z-40 overflow-hidden border-r text-sidebar-foreground",
          SIDEBAR_MOTION,
          isExpanded
            ? cn(EXPANDED_WIDTH, "border-border bg-sidebar")
            : cn(COLLAPSED_WIDTH, "pointer-events-none border-transparent"),
          isPeeking && "shadow-lg",
        )}
        aria-label={t("sidebar")}
      >
        {/* Already at its final width: the growing sidebar uncovers it without reflow. */}
        <div className={cn("flex h-full min-h-0 flex-col", EXPANDED_WIDTH)}>
          <AppSidebarHead />
          {/* Collapsed, only the expand button remains, floating over the page. */}
          {isExpanded ? (
            <>
              <AppSidebarNav />
              <Separator className="mx-3 w-auto shrink-0" />
              <div className="flex min-h-0 flex-1 flex-col overflow-hidden">{resolvedContext}</div>
              <div className="flex shrink-0 items-center gap-2 p-3">
                <SettingsButton />
              </div>
            </>
          ) : null}
        </div>
      </aside>
    </>
  );
}

function AppSidebarHead() {
  const { t } = useTranslation();
  const isOpen = useSidebarStore((state) => state.isOpen);
  const isPeeking = useSidebarStore((state) => state.isPeeking);
  const peek = useSidebarStore((state) => state.peek);
  const toggle = useSidebarStore((state) => state.toggle);
  const isExpanded = isOpen || isPeeking;
  const toggleLabel = isOpen
    ? t("collapse")
    : isPeeking ? t("pin") : t("expand");
  return (
    <div
      data-sidebar-part="head"
      className={cn("relative h-12 shrink-0", isExpanded && "border-b")}
    >
      {isExpanded ? (
        <>
          {/* The logo takes the place that the button leaves when the sidebar is pinned. */}
          <div
            data-sidebar-part="brand"
            className={cn(
              "absolute inset-y-0 left-3 flex items-center",
              SIDEBAR_MOTION,
              isOpen ? "scale-100 opacity-100" : "scale-75 opacity-0",
            )}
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
          {/* Same place while peeking and pinned; the button slides behind it. */}
          <div
            data-sidebar-part="workspace-slot"
            className="pointer-events-none absolute inset-y-0 inset-x-14 z-10 flex animate-in items-center justify-center overflow-hidden fade-in-0 duration-300 *:pointer-events-auto motion-reduce:animate-none"
          >
            <WorkspaceBadge tooltipSide="right" />
          </div>
        </>
      ) : null}
      {/* Moves only once pinned: while peeking it stays under the pointer for the click. */}
      <div className="pointer-events-none absolute top-1 right-3 left-1">
        {/* One animated property: two can drift apart on a busy frame. */}
        <div className={cn("flex justify-end", SIDEBAR_MOTION, isOpen ? "w-full" : "w-10")}>
          {/* During a peek there is no tooltip content to handle pointer dismissal. */}
          <Tooltip disableHoverableContent={isPeeking}>
            <TooltipTrigger asChild>
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                className="group/nav pointer-events-auto size-10"
                onPointerMove={(event) => {
                  if (!isOpen && !isPeeking && event.pointerType !== "touch") peek();
                }}
                onClick={toggle}
                aria-label={toggleLabel}
                aria-expanded={isExpanded}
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
      </div>
    </div>
  );
}

function AppSidebarNav() {
  const { t } = useTranslation();
  const lastOpenedSessionPath = useLastOpenedSessionPath();
  return (
    <nav
      className="flex shrink-0 flex-col gap-px px-3 pt-3 pb-2"
      aria-label={t("primary")}
    >
      {appNavItems.map((item) => (
        <SidebarNavLink
          key={item.to}
          item={item}
          targetPath={item.to === "/sessions" ? lastOpenedSessionPath : item.to}
        />
      ))}
    </nav>
  );
}

function SidebarNavLink({ item, targetPath }: { item: NavItem; targetPath: string }) {
  const { t } = useTranslation();
  const { icon: Icon, marker: Marker } = item;
  const { pathname } = useLocation();
  const isActive = isNavItemActive(pathname, item.to);
  const open = useSidebarStore((state) => state.open);
  return (
    <NavLink
      to={targetPath}
      onClick={(event) => {
        // Pins a peeking sidebar, unless the link opens in a new tab or window.
        if (!event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) open();
      }}
      data-active={isActive || undefined}
      className={navItemClassName(isActive)}
    >
      <Icon aria-hidden="true" />
      <span>{t(item.labelKey)}</span>
      {Marker ? <Marker /> : null}
    </NavLink>
  );
}

function SettingsButton() {
  const { t } = useTranslation();
  const { openSettings } = useSettingsDialog();
  return (
    <button
      type="button"
      className={navItemClassName(false)}
      onClick={openSettings}
      aria-label={t("settings")}
      aria-keyshortcuts="Control+, Meta+,"
    >
      <SidebarSettingsIcon aria-hidden="true" />
      <span className="mr-auto">{t("settings")}</span>
      <Kbd>{SETTINGS_SHORTCUT_HINT}</Kbd>
    </button>
  );
}
