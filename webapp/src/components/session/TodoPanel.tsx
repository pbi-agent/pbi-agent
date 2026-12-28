import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ComponentProps,
  type ReactNode,
} from "react";
import { useQuery } from "@tanstack/react-query";
import type { Components } from "react-markdown";
import {
  AlertTriangleIcon,
  CircleCheckIcon,
  CircleDotIcon,
  CircleIcon,
  CircleSlashIcon,
  ListChecksIcon,
  OctagonAlertIcon,
  type LucideIcon,
} from "lucide-react";

import { fetchWorkspaceFilePreview } from "../../api";
import type { WorkspaceFilePreviewPayload } from "../../types";
import { cn } from "@/lib/utils";
import { MarkdownContent } from "../shared/MarkdownContent";
import { Alert, AlertDescription } from "../ui/alert";
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "../ui/empty";
import { Segmented, SegmentedItem } from "../ui/segmented";
import { Skeleton } from "../ui/skeleton";
import { StatusLineGroup } from "../ui/status-line";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";
import { TraceIcon, TraceLine, TraceTitle } from "../ui/trace";
import { PanelAction, PanelStatus, PanelWell } from "../workspace/PanelParts";
import { claimFocus } from "../workspace/claimFocus";
import { workspaceFilePreviewQueryKey } from "./workspaceFileTreeQueries";

// Re-read the open file so ticks made by the agent show up live.
export const TODO_PREVIEW_REFETCH_INTERVAL_MS = 3000;

const TODO_FILE_NAME = "todo.md";

/** Workspace-relative paths of every `TODO.md` file, root first. */
export function findTodoFilePaths(paths: readonly string[]): string[] {
  return paths
    .filter((path) => {
      const name = path.split("/").pop() ?? "";
      return name.toLowerCase() === TODO_FILE_NAME;
    })
    .sort((left, right) => {
      const depth = left.split("/").length - right.split("/").length;
      return depth !== 0 ? depth : left.localeCompare(right);
    });
}

export type TodoStatus = "done" | "pending" | "progress" | "blocked" | "dropped";

const STATUS_BY_MARKER: Record<string, TodoStatus> = {
  " ": "pending",
  x: "done",
  X: "done",
  ">": "progress",
  "!": "blocked",
  "-": "dropped",
};

export const TODO_STATUS_META: Record<TodoStatus, {
  icon: LucideIcon;
  label: string;
  className: string;
  traceStatus?: ComponentProps<typeof TraceLine>["status"];
}> = {
  done: { icon: CircleCheckIcon, get label() { return msg("common.done"); }, className: "text-primary" },
  pending: { traceStatus: "pending", icon: CircleIcon, get label() { return msg("session.pending"); }, className: "text-muted-foreground" },
  progress: { traceStatus: "running", icon: CircleDotIcon, get label() { return msg("session.inProgress"); }, className: "text-primary" },
  blocked: { traceStatus: "error", icon: OctagonAlertIcon, get label() { return msg("session.blocked"); }, className: "text-destructive" },
  dropped: { icon: CircleSlashIcon, get label() { return msg("session.dropped"); }, className: "text-muted-foreground" },
};

export type TodoCounts = Record<TodoStatus, number> & { total: number };

const TODO_LINE_PATTERN = /^\s*(?:[-*+]|\d+[.)])\s+\[([ xX>!-])\]\s+(.*)/;

export type TodoItem = { status: TodoStatus; text: string };

/** Item text without its Markdown marks, for places that show plain text. */
function plainText(markdown: string): string {
  return markdown.replace(/\[([^\]]+)\]\([^)]*\)/g, "$1").replace(/\*\*|~~|`/g, "").trim();
}

/** The items of a TODO file in reading order, leaving out examples in code blocks. */
export function listTodoItems(content: string): TodoItem[] {
  const items: TodoItem[] = [];
  let inFence = false;
  for (const line of content.split("\n")) {
    if (/^\s*(```|~~~)/.test(line)) {
      inFence = !inFence;
      continue;
    }
    if (inFence) continue;
    const match = TODO_LINE_PATTERN.exec(line);
    if (match) items.push({ status: STATUS_BY_MARKER[match[1]], text: plainText(match[2]) });
  }
  return items;
}

export function countTodoItems(content: string): TodoCounts {
  const counts: TodoCounts = { done: 0, pending: 0, progress: 0, blocked: 0, dropped: 0, total: 0 };
  for (const { status } of listTodoItems(content)) {
    counts[status] += 1;
    counts.total += 1;
  }
  return counts;
}

type MdastNode = {
  type: string;
  value?: string;
  checked?: boolean | null;
  children?: MdastNode[];
  data?: { hProperties?: Record<string, unknown> };
};

const EXTENDED_MARKER_PATTERN = /^\[([>!-])\]\s+/;

function firstTextNode(node: MdastNode): MdastNode | null {
  const first = node.children?.[0];
  if (!first) return null;
  if (first.type === "text") return first;
  return first.type === "paragraph" ? firstTextNode(first) : null;
}

/**
 * Tags list items with `data-todo-status`. Handles GFM `[ ]`/`[x]` and the
 * `[>]`/`[!]`/`[-]` markers from the workspace TODO convention, and clears
 * `checked` so the default disabled checkbox is not rendered.
 */
function remarkTodoStatus() {
  return (tree: MdastNode) => {
    // Returns the statuses found in `node` and below, so each list item can
    // record which statuses its sub-items carry (for filtering).
    const visit = (node: MdastNode): Set<TodoStatus> => {
      let status: TodoStatus | null = null;
      if (node.type === "listItem") {
        if (typeof node.checked === "boolean") {
          status = node.checked ? "done" : "pending";
          node.checked = null;
        } else {
          const text = firstTextNode(node);
          const match = text?.value ? EXTENDED_MARKER_PATTERN.exec(text.value) : null;
          if (text?.value && match) {
            status = STATUS_BY_MARKER[match[1]];
            text.value = text.value.slice(match[0].length);
          }
        }
      }
      const below = new Set<TodoStatus>();
      for (const child of node.children ?? []) {
        for (const found of visit(child)) below.add(found);
      }
      if (node.type === "listItem") {
        const hProperties: Record<string, unknown> = { ...node.data?.hProperties };
        if (status) hProperties["data-todo-status"] = status;
        if (below.size > 0) hProperties["data-todo-nested"] = [...below].sort().join(" ");
        node.data = { ...node.data, hProperties };
      }
      if (status) below.add(status);
      return below;
    };
    visit(tree);
  };
}

const TODO_REMARK_PLUGINS = [remarkTodoStatus];

const TodoFilterContext = createContext<TodoStatus | null>(null);

function TodoListItem({
  status,
  nested,
  children,
}: {
  status: TodoStatus | undefined;
  nested: readonly string[];
  children: ReactNode;
}) {
  const filter = useContext(TodoFilterContext);
  const matches = filter === null || status === filter;
  // Keep a non-matching parent visible (dimmed) when a sub-item matches.
  if (!matches && (filter === null || !nested.includes(filter))) {
    return null;
  }
  const context = !matches ? "opacity-60" : null;
  if (!status) {
    return <li className={cn("mb-1 leading-relaxed last:mb-0", context)}>{children}</li>;
  }
  const { icon: Icon, label, className, traceStatus } = TODO_STATUS_META[status];
  return (
    <li data-todo-status={status} className={cn("-mx-2 mb-1 list-none rounded-md px-2 py-0.5 last:mb-0 [ul_&]:-ml-7", context)}>
      <TraceLine block status={traceStatus} className="items-start">
        <TraceIcon aria-hidden={false} className="mt-0.5">
          <Icon className={className} role="img" aria-label={label} />
        </TraceIcon>
        <TraceTitle block>
          {status === "dropped" ? <del>{children}</del> : children}
        </TraceTitle>
      </TraceLine>
    </li>
  );
}

const TODO_MARKDOWN_COMPONENTS: Components = {
  li(props) {
    const data = props as { "data-todo-status"?: TodoStatus; "data-todo-nested"?: string };
    const nested = data["data-todo-nested"]?.split(" ") ?? [];
    return (
      <TodoListItem status={data["data-todo-status"]} nested={nested}>
        {props.children}
      </TodoListItem>
    );
  },
};

function previewErrorMessage(error: WorkspaceFilePreviewPayload["error"]): string {
  switch (error) {
    case "too_large":
      return msg("session.thisFileIsTooLargeToPreview");
    case "binary":
      return msg("session.thisFileIsNotValidUTF8");
    case "not_found":
      return msg("session.thisFileNoLongerExists");
    default:
      return msg("common.thisFileCouldNotBeRead");
  }
}

const FILTERS: TodoStatus[] = ["progress", "blocked", "pending", "done", "dropped"];

/** Counts per status. Pressing one shows only those items. */
function TodoFilters({ counts, filter, onChange }: {
  counts: TodoCounts;
  filter: TodoStatus | null;
  onChange: (filter: TodoStatus | null) => void;
}) {
  const { t: msg } = useTranslation("ui");
  return (
    <StatusLineGroup aria-label={msg("session.filterByStatus")} data-todo-counts="">
      {FILTERS.filter(status => counts[status] > 0).map(status => {
        const label = msg(`session.todoFilter.${status}`, { count: counts[status] });
        const { icon: Icon, className } = TODO_STATUS_META[status];
        const active = filter === status;
        return (
          <PanelAction
            key={status}
            label={`${counts[status]} ${label}`}
            hint={active ? msg("session.showAllItems") : msg("session.showOnlyItems", { value0: label })}
            aria-pressed={active}
            onClick={() => onChange(active ? null : status)}
          >
            <Icon aria-hidden="true" className={className} />
            <span className="tabular-nums">{counts[status]}</span>
            <span className="hidden @lg/panel:inline">{label}</span>
          </PanelAction>
        );
      })}
    </StatusLineGroup>
  );
}

const CELL_CLASS: Record<TodoStatus, string> = {
  done: "bg-primary",
  progress: "bg-primary/60 motion-safe:animate-pulse",
  blocked: "bg-destructive",
  pending: "bg-muted-foreground/25",
  dropped: "bg-muted-foreground/10",
};

/** The whole list at a glance: one cell per item, which leads to it. */
function TodoMap({ items, onPick }: { items: TodoItem[]; onPick: (index: number) => void }) {
  const { t: msg } = useTranslation("ui");
  return (
    <div role="group" aria-label={msg("session.items")} className="flex min-w-0 gap-px" data-todo-map="">
      {items.map(({ status, text }, index) => (
        <Tooltip key={index}>
          <TooltipTrigger asChild>
            <button
              type="button"
              tabIndex={-1}
              aria-label={msg("common.labelled", { label: TODO_STATUS_META[status].label, value: text })}
              className="group/cell flex h-4 max-w-8 min-w-0 flex-1 cursor-pointer items-center outline-none"
              onClick={() => onPick(index)}
            >
              <span className={cn("h-1.5 w-full rounded-xs transition-all group-hover/cell:h-3", CELL_CLASS[status])} />
            </button>
          </TooltipTrigger>
          <TooltipContent side="bottom"><span className="line-clamp-2 text-left">{text}</span></TooltipContent>
        </Tooltip>
      ))}
    </div>
  );
}

function TodoPage({ path, query, filter, onClearFilter, step, onStepShown }: {
  path: string;
  query: ReturnType<typeof useTodoFile>;
  filter: TodoStatus | null;
  onClearFilter: () => void;
  /** Item to go to once the file is there. */
  step: number | null;
  onStepShown: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  const { data, isPending, isError, items, counts } = query;
  const pageRef = useRef<HTMLDivElement>(null);
  const content = data?.content ?? null;
  const loaded = Boolean(content);
  const goTo = useCallback((index: number) => {
    onClearFilter();
    // The item may have been filtered out until now.
    requestAnimationFrame(() => {
      const item = pageRef.current?.querySelectorAll<HTMLElement>("li[data-todo-status]")[index];
      item?.scrollIntoView({ block: "center", behavior: "smooth" });
      item?.toggleAttribute("data-arrived", true);
      window.setTimeout(() => item?.removeAttribute("data-arrived"), 1200);
    });
  }, [onClearFilter]);
  useEffect(() => {
    if (step === null || !loaded) return;
    goTo(step);
    onStepShown();
  }, [step, loaded, goTo, onStepShown]);
  if (isPending) {
    return (
      <div className="flex flex-col gap-2 p-5" aria-busy="true">
        <Skeleton className="h-4 w-1/3" />
        <Skeleton className="h-4 w-full" />
        <Skeleton className="h-4 w-5/6" />
      </div>
    );
  }
  if (isError || data?.error) {
    return (
      <div className="p-3">
        <Alert variant="destructive">
          <AlertTriangleIcon />
          <AlertDescription>{previewErrorMessage(data?.error ?? null)}</AlertDescription>
        </Alert>
      </div>
    );
  }
  if (!content?.trim()) {
    return (
      <Empty>
        <EmptyHeader>
          <EmptyTitle>{msg("session.emptyFile")}</EmptyTitle>
          <EmptyDescription>{msg("session.hasNoContentYet", { value0: path })}</EmptyDescription>
        </EmptyHeader>
      </Empty>
    );
  }
  return (
    <div ref={pageRef} className="mx-auto flex w-full max-w-3xl flex-col gap-4 px-6 py-5">
      {items.length > 0 ? (
        <div className="flex flex-col gap-1.5">
          <p className="text-xs text-muted-foreground" aria-live="polite">
            <span className="text-foreground tabular-nums">{counts.done} {msg("common.of")} {counts.total - counts.dropped}</span> {msg("shared.done")}
          </p>
          <TodoMap items={items} onPick={goTo} />
        </div>
      ) : null}
      <div className="min-w-0 text-sm" data-todo-content="">
        <TodoFilterContext.Provider value={filter}>
          <MarkdownContent
            content={content}
            remarkPlugins={TODO_REMARK_PLUGINS}
            components={TODO_MARKDOWN_COMPONENTS}
          />
        </TodoFilterContext.Provider>
      </div>
    </div>
  );
}

const noop = () => {};

function useTodoFile(path: string | null, workspaceKey: string | null) {
  const { data, isPending, isError } = useQuery({
    queryKey: workspaceFilePreviewQueryKey(workspaceKey, path),
    queryFn: () => fetchWorkspaceFilePreview(workspaceKey, path ?? ""),
    enabled: path !== null,
    refetchInterval: TODO_PREVIEW_REFETCH_INTERVAL_MS,
  });
  const content = data?.content ?? "";
  const items = useMemo(() => listTodoItems(content), [content]);
  const counts = useMemo(() => countTodoItems(content), [content]);
  return { data, isPending, isError, items, counts };
}

export function TodoPanel({ paths, workspaceKey, step = null, onStepShown = noop }: {
  paths: readonly string[];
  workspaceKey: string | null;
  /** Item of the first file to go to, asked for by the strip in the chat. */
  step?: number | null;
  onStepShown?: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  const firstPath = paths[0] ?? null;
  const [selectedPath, setSelectedPath] = useState<string | null>(firstPath);
  if (step !== null && selectedPath !== firstPath) setSelectedPath(firstPath);
  const path = selectedPath && paths.includes(selectedPath) ? selectedPath : firstPath;
  const query = useTodoFile(path, workspaceKey);
  const [chosen, setChosen] = useState<{ path: string | null; filter: TodoStatus | null }>({ path, filter: null });
  // Drop the filter with the file, and once live edits leave no item with that status.
  const filter = chosen.path === path && chosen.filter && query.counts[chosen.filter] > 0 ? chosen.filter : null;
  const clearFilter = useCallback(() => setChosen({ path, filter: null }), [path]);
  const scrollerRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    claimFocus(scrollerRef.current);
  }, []);

  return (
    <>
      <PanelWell>
        <div ref={scrollerRef} tabIndex={0} className="flex min-h-0 flex-1 flex-col overflow-x-hidden overflow-y-auto outline-none">
          {path ? (
            <TodoPage key={path} path={path} query={query} filter={filter} onClearFilter={clearFilter} step={step} onStepShown={onStepShown} />
          ) : (
            <Empty>
              <EmptyHeader>
                <EmptyMedia variant="icon">
                  <ListChecksIcon />
                </EmptyMedia>
                <EmptyTitle>{msg("session.noTODOMd")}</EmptyTitle>
                <EmptyDescription>{msg("session.addATODOMdFileToThe")}</EmptyDescription>
              </EmptyHeader>
            </Empty>
          )}
        </div>
      </PanelWell>
      <PanelStatus>
        <TodoFilters counts={query.counts} filter={filter} onChange={(next) => setChosen({ path, filter: next })} />
        {paths.length > 1 && path ? (
          <Segmented aria-label={msg("session.todoFiles")} value={path} onValueChange={setSelectedPath}>
            {paths.map((item) => <SegmentedItem key={item} value={item}>{item}</SegmentedItem>)}
          </Segmented>
        ) : null}
      </PanelStatus>
    </>
  );
}
