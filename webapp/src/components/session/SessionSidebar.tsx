import { useTranslation } from "react-i18next";
import { locale } from "@/i18n/format";
import { msg } from "@/i18n";
import { folderName } from "@/lib/folderName";
import { type MouseEvent, type ReactNode, useContext, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  ChevronRightIcon,
  ListFilterIcon,
  MoreHorizontalIcon,
  PlusIcon,
} from "lucide-react";
import { WorktreeIcon } from "../WorktreeIcon";
import { SessionAttentionContext } from "../../hooks/useSessionAttention";
import { cn } from "../../lib/utils";
import type { SessionRecord } from "../../types";
import { Button } from "../ui/button";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "../ui/collapsible";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "../ui/dropdown-menu";
import { Kbd } from "../ui/kbd";
import { Skeleton } from "../ui/skeleton";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";
import { TruncatedText } from "../TruncatedText";
import { EmptyState } from "../shared/EmptyState";
import { LoadingSpinner } from "../shared/LoadingSpinner";
import { NEW_SESSION_SHORTCUT } from "./newSessionShortcut";
import { SidebarSearchField } from "./SidebarSearchField";

function useDateAliases() {
  const [today, setToday] = useState(() => new Date());
  useEffect(() => {
    const midnight = new Date(today);
    midnight.setHours(24, 0, 0, 0);
    const timer = window.setTimeout(() => setToday(new Date()), midnight.getTime() - Date.now());
    return () => window.clearTimeout(timer);
  }, [today]);

  const yesterday = new Date(today);
  yesterday.setDate(today.getDate() - 1);
  return new Map([
    [today.toLocaleDateString(locale()), msg("common.today")],
    [yesterday.toLocaleDateString(locale()), msg("common.yesterday")],
  ]);
}

/** Status marker at the end of a row. The actions button takes its place on hover. */
const SESSION_MARKER_CLASSES =
  "inline-flex shrink-0 items-center justify-center group-hover/session:hidden group-data-menu-open/session:hidden";

function sessionHref(sessionId: string): string {
  return `/sessions/${encodeURIComponent(sessionId)}`;
}

function shouldResumeInCurrentTab(event: MouseEvent<HTMLAnchorElement>): boolean {
  return (
    event.button === 0 &&
    !event.altKey &&
    !event.ctrlKey &&
    !event.metaKey &&
    !event.shiftKey &&
    !event.defaultPrevented
  );
}

function isProcessingSession(status: SessionRecord["status"]): boolean {
  return status === "starting" || status === "running";
}

function groupSessions(sessions: SessionRecord[], groupBy: "workspace" | "date") {
  // Reserve the first group for pins, distinct from any workspace name.
  const pinned: SessionRecord[] = [];
  const groups = new Map<string | null, SessionRecord[]>([[null, pinned]]);
  for (const session of sessions) {
    if (session.pinned) {
      pinned.push(session);
      continue;
    }
    const label = groupBy === "workspace"
      ? session.directory
      : new Date(session.updated_at).toLocaleDateString(locale());
    const group = groups.get(label);
    if (group) group.push(session);
    else groups.set(label, [session]);
  }
  if (!pinned.length) groups.delete(null);
  return groups;
}

export type SessionSidebarProps = {
  sessions: SessionRecord[];
  isLoading: boolean;
  loadingMore?: boolean;
  onLoadMore?: () => void;
  onRetry?: () => void;
  activeSessionId: string | null;
  onNewSession: () => void;
  onResumeSession: (sessionId: string) => void;
  /** What the menu of a session offers. */
  renderMenu: (session: SessionRecord) => ReactNode;
  searchQuery?: string;
  onSearchQueryChange?: (query: string) => void;
};

/**
 * Session list panel rendered inside the unified app sidebar's context slot.
 * It does not render primary navigation, settings, or its own collapse toggle — those
 * concerns belong to the shared {@link AppSidebarLayout}.
 */
export function SessionSidebar({
  sessions,
  isLoading,
  loadingMore,
  onLoadMore,
  onRetry,
  activeSessionId,
  onNewSession,
  onResumeSession,
  renderMenu,
  searchQuery = "",
  onSearchQueryChange,
}: SessionSidebarProps) {
  const { t: msg } = useTranslation("ui");
  const [groupBy, setGroupBy] = useState<"workspace" | "date">(() =>
    localStorage.getItem("session-grouping") === "workspace" ? "workspace" : "date",
  );
  const dateAliases = useDateAliases();
  const groups = groupSessions(sessions, groupBy);
  const unread = useContext(SessionAttentionContext);
  const [openMenuSessionId, setOpenMenuSessionId] = useState<string | null>(null);

  function renderSession(session: SessionRecord) {
    const menuOpen = openMenuSessionId === session.session_id;
    const isProcessing = isProcessingSession(session.status);
    return (
      <div
        key={session.session_id}
        data-active={activeSessionId === session.session_id || undefined}
        data-menu-open={menuOpen || undefined}
        className="group/session relative w-full rounded-md transition-colors hover:bg-hover data-active:bg-primary/10 data-active:hover:bg-primary/20"
      >
        <Link
          className="flex min-h-9 w-full min-w-0 items-center gap-2 rounded-md px-3 py-2 text-left outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
          to={sessionHref(session.session_id)}
          onClick={(event) => {
            setOpenMenuSessionId(null);
            if (!shouldResumeInCurrentTab(event)) {
              return;
            }
            event.preventDefault();
            onResumeSession(session.session_id);
          }}
        >
          <TruncatedText
            tooltipSide="right"
            transitionKey={session.title ? session.session_id : undefined}
            className="block flex-1 text-sm font-medium text-foreground group-hover/session:pr-7 group-data-active/session:text-primary group-data-menu-open/session:pr-7"
          >
            {session.title || msg("session.untitledSession")}
          </TruncatedText>
          {session.worktree_path ? (
            <WorktreeIcon role="img" aria-label={msg("session.worksInItsOwnWorktree")} className="size-3.5 shrink-0 text-muted-foreground group-hover/session:hidden group-data-menu-open/session:hidden" />
          ) : null}
          {isProcessing ? (
            <span
              className={cn(SESSION_MARKER_CLASSES, "text-primary")}
              role="status"
              aria-label={msg("session.sessionProcessing")}
            >
              <LoadingSpinner size="sm" />
            </span>
          ) : unread.has(session.session_id) ? (
            <span
              role="img"
              aria-label={msg("session.unreadSessionCompletion")}
              className={cn(SESSION_MARKER_CLASSES, "size-2 rounded-full bg-chart-1")}
            />
          ) : null}
        </Link>

        <div className="pointer-events-none absolute top-1.5 right-2 opacity-0 transition-opacity group-hover/session:pointer-events-auto group-hover/session:opacity-100 group-data-menu-open/session:pointer-events-auto group-data-menu-open/session:opacity-100 has-focus-visible:pointer-events-auto has-focus-visible:opacity-100">
          <DropdownMenu
            open={menuOpen}
            onOpenChange={(open) => {
              setOpenMenuSessionId(open ? session.session_id : null);
            }}
          >
            <DropdownMenuTrigger asChild>
              <Button
                type="button"
                variant="ghost"
                size="icon-xs"
                aria-label={msg("common.openActionsFor", { value0: session.title || msg("session.untitledSession") })}
                onClick={(event) => event.stopPropagation()}
              >
                <MoreHorizontalIcon />
              </Button>
            </DropdownMenuTrigger>
            {renderMenu(session)}
          </DropdownMenu>
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0 flex-col gap-2 px-3 pt-3" aria-label={msg("session.sessionList")}>
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-sm font-semibold">Sessions</h2>
        <DropdownMenu>
          <Tooltip>
            <TooltipTrigger asChild>
              <DropdownMenuTrigger asChild>
                <Button className="ml-auto" variant="ghost" size="icon-xs" aria-label={msg("session.groupSessions")}>
                  <ListFilterIcon />
                </Button>
              </DropdownMenuTrigger>
            </TooltipTrigger>
            <TooltipContent side="bottom">{msg("session.groupSessions")}</TooltipContent>
          </Tooltip>
          <DropdownMenuContent align="end">
            <DropdownMenuRadioGroup value={groupBy} onValueChange={(value) => {
              if (value !== "workspace" && value !== "date") return;
              setGroupBy(value);
              localStorage.setItem("session-grouping", value);
            }}>
              <DropdownMenuRadioItem value="date">Date</DropdownMenuRadioItem>
              <DropdownMenuRadioItem value="workspace">{msg("common.workspace")}</DropdownMenuRadioItem>
            </DropdownMenuRadioGroup>
          </DropdownMenuContent>
        </DropdownMenu>
        <Tooltip>
          <TooltipTrigger asChild>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={onNewSession}
              aria-keyshortcuts={NEW_SESSION_SHORTCUT}
            >
              <PlusIcon data-icon="inline-start" />
              {msg("common.new")}
            </Button>
          </TooltipTrigger>
          <TooltipContent side="bottom">
            <span>{msg("session.newSession")}</span>
            <Kbd>{NEW_SESSION_SHORTCUT}</Kbd>
          </TooltipContent>
        </Tooltip>
      </div>

      <SidebarSearchField
        value={searchQuery}
        onChange={(nextQuery) => onSearchQueryChange?.(nextQuery)}
        placeholder={msg("session.searchSessions")}
        ariaLabel={msg("session.searchSessions")}
        clearLabel={msg("session.clearSessionSearch")}
      />

      <div className="flex min-h-0 flex-1 flex-col gap-px overflow-y-auto pt-1 pb-3">
        {isLoading ? (
          <>
            <Skeleton className="h-9 w-full" />
            <Skeleton className="h-9 w-full" />
            <Skeleton className="h-9 w-full" />
          </>
        ) : sessions.length === 0 ? (
          <EmptyState
            title={searchQuery.trim() ? msg("session.noMatchingSessions") : msg("session.noSessions")}
            description={
              searchQuery.trim()
                ? msg("session.tryADifferentSearchTerm")
                : msg("session.startANewSessionToBegin")
            }
          />
        ) : (
          Array.from(groups, ([label, items]) => (
            <Collapsible key={label === null ? "pinned" : `${groupBy}:${label}`} defaultOpen className="shrink-0">
              <h3>
                <CollapsibleTrigger asChild>
                  <button
                    type="button"
                    title={label !== null && groupBy === "workspace" ? label : undefined}
                    className="group flex w-full items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    <span className="truncate">
                      {label === null ? msg("session.pinned") : groupBy === "workspace" ? folderName(label) : dateAliases.get(label) ?? label}
                    </span>
                    <ChevronRightIcon className="size-3 shrink-0 group-aria-expanded:rotate-90" />
                  </button>
                </CollapsibleTrigger>
              </h3>
              <CollapsibleContent>
                <div className="flex flex-col gap-px">{items.map(renderSession)}</div>
              </CollapsibleContent>
            </Collapsible>
          ))
        )}
        {onRetry || onLoadMore || loadingMore ? (
          <Button variant="ghost" size="sm" disabled={loadingMore} onClick={onRetry ?? onLoadMore}>
            {onRetry ? msg("session.retryLoadingSessions") : loadingMore ? msg("common.loading") : msg("session.loadMore")}
          </Button>
        ) : null}
      </div>
    </div>
  );
}
