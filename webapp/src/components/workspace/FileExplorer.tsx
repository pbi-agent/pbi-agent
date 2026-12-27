import { useTranslation } from "react-i18next";
import { countLabel } from "@/i18n/format";
import { cn } from "@/lib/utils";
import { ChevronRightIcon, SearchIcon, XIcon } from "lucide-react";
import {
  memo, useEffect, useId, useMemo, useRef, useState, type KeyboardEvent, type Ref,
} from "react";
import type { GitFileStatus, WorkspaceFileTreeItem } from "../../types";
import { Alert, AlertDescription } from "../ui/alert";
import { Kbd } from "../ui/kbd";
import { Reveal } from "../ui/reveal";
import { Skeleton } from "../ui/skeleton";
import { FileIcon, FolderIcon, FolderPath, GitStatus } from "./FileParts";
import { searchFiles, type FileMatch } from "./fileSearch";
import { STATUS_INFO, buildTree, parentFolders, splitPath, type FileNode, type FolderNode, type TreeNode } from "./fileTree";

type OpenFile = (path: string, status: GitFileStatus | null) => void;

const ROW_CLASS =
  "flex h-6.5 w-full min-w-0 cursor-pointer items-center gap-1.5 rounded-md pr-2 text-left text-xs text-foreground/85 outline-none hover:bg-hover hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/60 focus-visible:ring-inset data-selected:bg-primary/12 data-selected:font-medium data-selected:text-primary";

const FileRow = memo(function FileRow({ node, selected, first, onOpen }: {
  node: FileNode;
  selected: boolean;
  first: boolean;
  onOpen: OpenFile;
}) {
  return (
    <li role="treeitem" aria-selected={selected}>
      <button
        type="button"
        // Tab reaches the tree once; arrow keys move inside it.
        tabIndex={selected || first ? 0 : -1}
        data-tree-row="file"
        data-path={node.path}
        data-selected={selected || undefined}
        className={cn(ROW_CLASS, "pl-5.5")}
        title={node.path}
        onClick={() => onOpen(node.path, node.status)}
      >
        <FileIcon path={node.path} image={node.image} />
        <span className={cn("min-w-0 flex-1 truncate", node.status && !selected && STATUS_INFO[node.status].className)}>
          {node.name}
        </span>
        {node.status ? <GitStatus status={node.status} /> : null}
      </button>
    </li>
  );
});

type TreeProps = {
  expanded: ReadonlySet<string>;
  selected: string | null;
  /** Path of the row at the top. */
  first: string;
  onToggle: (path: string) => void;
  onOpen: OpenFile;
};

function FolderRow({ node, ...tree }: TreeProps & { node: FolderNode }) {
  const open = tree.expanded.has(node.path);
  return (
    <li role="treeitem" aria-expanded={open}>
      <button
        type="button"
        tabIndex={node.path === tree.first ? 0 : -1}
        data-tree-row="folder"
        data-path={node.path}
        className={cn(ROW_CLASS, "pl-1")}
        title={node.path}
        onClick={() => tree.onToggle(node.path)}
      >
        <ChevronRightIcon
          aria-hidden="true"
          className={cn("size-3 shrink-0 text-muted-foreground transition-transform motion-reduce:transition-none", open && "rotate-90")}
        />
        <FolderIcon path={node.path} open={open} />
        <span className="min-w-0 flex-1 truncate">{node.name}</span>
        {node.changed > 0 && !open ? (
          <span
            role="img"
            aria-label={countLabel(node.changed, "changedFile")}
            data-changed-count=""
            className="shrink-0 text-xs text-usage-amber tabular-nums"
          >
            {node.changed}
          </span>
        ) : null}
      </button>
      <Reveal open={open}>
        <ul role="group" className="ml-2.5 border-l pl-1">
          <TreeRows nodes={node.children} {...tree} />
        </ul>
      </Reveal>
    </li>
  );
}

function TreeRows({ nodes, ...tree }: TreeProps & { nodes: TreeNode[] }) {
  return nodes.map((node) => (node.kind === "folder"
    ? <FolderRow key={node.path} node={node} {...tree} />
    : (
      <FileRow
        key={node.path}
        node={node}
        selected={node.path === tree.selected}
        first={node.path === tree.first}
        onOpen={tree.onOpen}
      />
    )));
}

/** Arrow keys move through the rows that show, like in any file tree. */
function moveInTree(event: KeyboardEvent<HTMLUListElement>) {
  const rows = [...event.currentTarget.querySelectorAll<HTMLButtonElement>("[data-tree-row]")]
    .filter((row) => !row.closest("[inert]"));
  const row = (event.target as Element).closest<HTMLButtonElement>("[data-tree-row]");
  const index = row ? rows.indexOf(row) : -1;
  const open = row?.parentElement?.getAttribute("aria-expanded");
  const go = (next: HTMLElement | null | undefined) => next?.focus();
  const move: Record<string, () => void> = {
    ArrowDown: () => go(rows[index + 1] ?? rows[index]),
    ArrowUp: () => go(rows[Math.max(0, index - 1)]),
    Home: () => go(rows[0]),
    End: () => go(rows.at(-1)),
    ArrowRight: () => (open === "false" ? row?.click() : go(rows[index + 1])),
    ArrowLeft: () => {
      if (open === "true") row?.click();
      else go(row?.closest("[role=group]")?.closest("[role=treeitem]")?.querySelector<HTMLElement>("[data-tree-row]"));
    },
  };
  if (!move[event.key] || event.altKey || event.ctrlKey || event.metaKey) return;
  event.preventDefault();
  move[event.key]();
}

function Highlighted({ path, from, to, hits }: { path: string; from: number; to: number; hits: ReadonlySet<number> }) {
  return [...path.slice(from, to)].map((letter, index) => (
    hits.has(from + index) ? <b key={index} className="font-semibold text-primary">{letter}</b> : letter
  ));
}

function SearchResults({ id, matches, active, onOpen }: {
  id: string;
  matches: FileMatch<WorkspaceFileTreeItem>[];
  active: number;
  onOpen: OpenFile;
}) {
  const { t: msg } = useTranslation("ui");
  if (!matches.length) return <p className="px-2 py-3 text-xs text-muted-foreground">{msg("workspace.noFileMatches")}</p>;
  return (
    <ul id={id} role="listbox" aria-label={msg("workspace.matchingFiles")} className="flex flex-col">
      {matches.map(({ item, hits }, index) => {
        const { folder, name } = splitPath(item.path);
        return (
          <li
            key={item.path}
            id={`${id}-${index}`}
            role="option"
            aria-selected={index === active}
            ref={index === active ? (row) => row?.scrollIntoView?.({ block: "nearest" }) : undefined}
            className="flex min-h-8 min-w-0 cursor-pointer items-center gap-2 rounded-md px-2 text-xs hover:bg-hover aria-selected:bg-primary/12"
            title={item.path}
            // Keep typing in the search field.
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => onOpen(item.path, item.git_status ?? null)}
          >
            <FileIcon path={item.path} image={item.kind === "image"} />
            <span className="max-w-3/4 shrink-0 truncate">
              <Highlighted path={item.path} from={folder.length} to={item.path.length} hits={hits} />
            </span>
            <FolderPath path={folder} className="flex-1 text-muted-foreground" />
            {item.git_status ? <GitStatus status={item.git_status} /> : null}
            <span className="sr-only">{name}</span>
          </li>
        );
      })}
    </ul>
  );
}

function useExpandedFolders(selected: string | null, revision: number) {
  const [state, setState] = useState<{ expanded: ReadonlySet<string>; revision: number }>({
    expanded: new Set(), revision: -1,
  });
  // Opening a file from elsewhere also opens the folders on the way to it.
  if (selected !== null && state.revision !== revision) {
    setState({ expanded: new Set([...state.expanded, ...parentFolders(selected)]), revision });
  }
  function toggle(path: string) {
    setState(({ expanded, revision: seen }) => {
      const next = new Set(expanded);
      if (!next.delete(path)) next.add(path);
      return { expanded: next, revision: seen };
    });
  }
  return [state.expanded, toggle] as const;
}

type FileExplorerProps = {
  items: WorkspaceFileTreeItem[];
  loading: boolean;
  error: string | null;
  /** The open file. Each opening has its own revision, which brings its row into view. */
  selected: string | null;
  revision: number;
  onOpen: OpenFile;
  searchRef?: Ref<HTMLInputElement>;
};

export function FileExplorer({ items, loading, error, selected, revision, onOpen, searchRef }: FileExplorerProps) {
  const { t: msg } = useTranslation("ui");
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const listId = useId();
  const treeRef = useRef<HTMLUListElement>(null);
  const tree = useMemo(() => buildTree(items), [items]);
  const matches = useMemo(() => searchFiles(items, query), [items, query]);
  const [expanded, toggle] = useExpandedFolders(selected, revision);
  const searching = query.trim() !== "";

  useEffect(() => {
    const row = treeRef.current?.querySelector("[data-tree-row][data-selected]");
    row?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
  }, [revision, searching]);

  function open(path: string, status: GitFileStatus | null) {
    setQuery("");
    onOpen(path, status);
  }

  function handleSearchKey(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Escape" && query) {
      event.preventDefault();
      setQuery("");
    } else if (event.key === "ArrowDown" && !searching) {
      event.preventDefault();
      treeRef.current?.querySelector<HTMLElement>("[data-tree-row]")?.focus();
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      setActive((index) => (index + step + matches.length) % Math.max(1, matches.length));
    } else if (event.key === "Enter" && matches[active]) {
      event.preventDefault();
      const { item } = matches[active];
      open(item.path, item.git_status ?? null);
    }
  }

  return (
    <div className="flex size-full min-h-0 flex-col" data-file-explorer="">
      <div className="group/search flex h-8 shrink-0 items-center gap-1.5 px-2 text-muted-foreground focus-within:text-foreground">
        <SearchIcon aria-hidden="true" className="size-3.5 shrink-0" />
        <input
          ref={searchRef}
          type="text"
          role="combobox"
          aria-label={msg("workspace.searchFiles")}
          aria-expanded={searching}
          aria-controls={listId}
          aria-activedescendant={searching && matches.length ? `${listId}-${active}` : undefined}
          aria-autocomplete="list"
          autoComplete="off"
          spellCheck={false}
          placeholder={msg("workspace.goToFile")}
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setActive(0);
          }}
          onKeyDown={handleSearchKey}
          className="h-full min-w-0 flex-1 bg-transparent text-xs text-foreground outline-none placeholder:text-muted-foreground"
        />
        {query ? (
          <button
            type="button"
            aria-label={msg("workspace.clearFileSearch")}
            className="cursor-pointer rounded-sm p-0.5 outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring"
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => setQuery("")}
          >
            <XIcon aria-hidden="true" className="size-3.5" />
          </button>
        ) : <Kbd className="group-focus-within/search:invisible">/</Kbd>}
      </div>
      <div className="min-h-0 flex-1 overflow-x-hidden overflow-y-auto px-1 pb-2">
        {error ? (
          <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert>
        ) : loading ? (
          <div className="flex flex-col gap-2 p-2" aria-label={msg("workspace.loadingFiles")}>
            <Skeleton className="h-4 w-2/3" />
            <Skeleton className="h-4 w-1/2" />
            <Skeleton className="h-4 w-3/4" />
          </div>
        ) : searching ? (
          <SearchResults id={listId} matches={matches} active={active} onOpen={open} />
        ) : tree.length === 0 ? (
          <p className="px-2 py-3 text-xs text-muted-foreground">{msg("workspace.noFilesFound")}</p>
        ) : (
          <ul ref={treeRef} role="tree" aria-label={msg("workspace.workspaceFiles")} onKeyDown={moveInTree}>
            <TreeRows
              nodes={tree}
              expanded={expanded}
              selected={selected}
              first={tree[0].path}
              onToggle={toggle}
              onOpen={onOpen}
            />
          </ul>
        )}
      </div>
    </div>
  );
}
