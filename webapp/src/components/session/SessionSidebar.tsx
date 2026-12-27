import { useTranslation } from "react-i18next";
import { locale } from "@/i18n/format";
import { msg } from "@/i18n";
import { folderName } from "@/lib/folderName";
import { type FormEvent, type MouseEvent, useContext, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  ChevronRightIcon,
  ListFilterIcon,
  MoreHorizontalIcon,
  PencilIcon,
  PinIcon,
  PinOffIcon,
  PlusIcon,
  Trash2Icon,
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
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "../ui/dropdown-menu";
import { Input } from "../ui/input";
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

function PinMenuItem({ session, onTogglePin }: {
  session: SessionRecord;
  onTogglePin: (session: SessionRecord) => void;
}) {
  const { t: msg } = useTranslation("ui");
  return (
    <DropdownMenuItem onSelect={() => onTogglePin(session)}>
      {session.pinned ? <PinOffIcon /> : <PinIcon />}
      {session.pinned ? msg("session.unpinSession") : msg("session.pinSession")}
    </DropdownMenuItem>
  );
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
  onUpdateSession: (session: SessionRecord, title: string) => Promise<void>;
  onTogglePin: (session: SessionRecord) => void;
  onDeleteSession: (session: SessionRecord) => void;
  searchQuery?: string;
  onSearchQueryChange?: (query: string) => void;
};

/**
 * Session list panel rendered inside the unified app sidebar's context slot.
 * It owns inline edit/delete affordances for each saved session but no longer
 * renders primary navigation, settings, or its own collapse toggle — those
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
  onUpdateSession,
  onTogglePin,
  onDeleteSession,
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
  const [editingSessionId, setEditingSessionId] = useState<string | null>(null);
  const [draftTitle, setDraftTitle] = useState("");
  const [savingSessionId, setSavingSessionId] = useState<string | null>(null);
  const [editError, setEditError] = useState<string | null>(null);

  const beginEdit = (session: SessionRecord) => {
    setOpenMenuSessionId(null);
    setEditingSessionId(session.session_id);
    setDraftTitle(session.title ?? "");
    setEditError(null);
  };

  const cancelEdit = () => {
    if (savingSessionId) return;
    setEditingSessionId(null);
    setDraftTitle("");
    setEditError(null);
  };

  const saveEdit = async (event: FormEvent<HTMLFormElement>, session: SessionRecord) => {
    event.preventDefault();
    const nextTitle = draftTitle.trim();
    if (!nextTitle || nextTitle === session.title || savingSessionId) return;
    setSavingSessionId(session.session_id);
    setEditError(null);
    try {
      await onUpdateSession(session, nextTitle);
      setEditingSessionId(null);
      setDraftTitle("");
    } catch (error) {
      setEditError(error instanceof Error ? error.message : msg("session.unableToUpdateSessionTitle"));
    } finally {
      setSavingSessionId(null);
    }
  };

  function renderSession(session: SessionRecord) {
    const menuOpen = openMenuSessionId === session.session_id;
    const isEditing = editingSessionId === session.session_id;
    const isSaving = savingSessionId === session.session_id;
    const trimmedDraft = draftTitle.trim();
    const saveDisabled = !trimmedDraft || trimmedDraft === session.title || isSaving;
    const isProcessing = isProcessingSession(session.status);
    return (
      <div
        key={session.session_id}
        data-active={activeSessionId === session.session_id || undefined}
        data-menu-open={menuOpen || undefined}
        data-editing={isEditing || undefined}
        className="group/session relative w-full rounded-md transition-colors hover:bg-hover data-active:bg-primary/10 data-active:hover:bg-primary/20"
      >
        {isEditing ? (
          <form
            className="flex flex-col gap-2 p-2"
            onSubmit={(event) => {
              void saveEdit(event, session);
            }}
          >
            <label className="sr-only" htmlFor={`session-title-${session.session_id}`}>
              {msg("session.sessionTitle")}
            </label>
            <Input
              id={`session-title-${session.session_id}`}
              value={draftTitle}
              placeholder={msg("session.untitledSession")}
              onChange={(event) => setDraftTitle(event.target.value)}
              autoFocus
              aria-invalid={Boolean(editError)}
            />
            {editError ? (
              <p role="alert" className="text-xs text-destructive">{editError}</p>
            ) : null}
            <div className="flex items-center gap-2">
              <Button type="submit" size="sm" disabled={saveDisabled}>
                {isSaving ? msg("common.saving") : msg("session.save")}
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={isSaving}
                onClick={cancelEdit}
              >
                {msg("common.cancel")}
              </Button>
            </div>
          </form>
        ) : (
          <>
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
              <DropdownMenuContent align="end" className="w-max whitespace-nowrap">
                <DropdownMenuGroup>
                  <PinMenuItem session={session} onTogglePin={onTogglePin} />
                  <DropdownMenuItem
                    onClick={() => beginEdit(session)}
                  >
                    <PencilIcon />
                    {msg("session.editTitle")}
                  </DropdownMenuItem>
                  <DropdownMenuItem
                    variant="destructive"
                    onClick={() => {
                      setOpenMenuSessionId(null);
                      onDeleteSession(session);
                    }}
                  >
                    <Trash2Icon />
                    {msg("common.delete")}
                  </DropdownMenuItem>
                </DropdownMenuGroup>
              </DropdownMenuContent>
            </DropdownMenu>
            </div>
          </>
        )}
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
