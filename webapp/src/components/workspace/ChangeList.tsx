import { useTranslation } from "react-i18next";
import { CheckIcon, ChevronRightIcon, MinusIcon, PlusIcon } from "lucide-react";
import { useMemo, type ReactNode } from "react";
import { cn } from "@/lib/utils";
import type { WorkspaceFileChange } from "../../types";
import { Reveal } from "../ui/reveal";
import { FileIcon, FolderIcon, FolderPath, GitStatus, LineCounts } from "./FileParts";
import type { ChangeArrangement } from "./changeGroups";
import { splitPath, type FolderNode, type TreeNode } from "./fileTree";

type RowProps = {
  current: string | null;
  isViewed: (file: WorkspaceFileChange) => boolean;
  isOut: (file: WorkspaceFileChange) => boolean;
  onPick: (path: string) => void;
  /** Missing for changes that are committed already. */
  onOutChange?: (file: WorkspaceFileChange, out: boolean) => void;
};

/** Covers the status of a file while the pointer is on its row. */
function OutButton({ name, out, onClick }: { name: string; out: boolean; onClick: () => void }) {
  const { t: msg } = useTranslation("ui");
  const Icon = out ? PlusIcon : MinusIcon;
  return (
    <button
      type="button"
      aria-label={out ? msg("workspace.commitToo", { value0: name }) : msg("workspace.leaveOutOfTheCommit", { value0: name })}
      title={out ? msg("workspace.commitItToo") : msg("workspace.excludeAction")}
      className="absolute inset-y-0.5 right-1 grid w-5 cursor-pointer place-items-center rounded-sm bg-hover text-foreground opacity-0 outline-none group-hover/file:opacity-100 focus-visible:opacity-100 focus-visible:ring-2 focus-visible:ring-ring/60"
      onClick={onClick}
    >
      <Icon aria-hidden="true" className="size-3.5" />
    </button>
  );
}

function FileRow({ file, withFolder = false, current, isViewed, isOut, onPick, onOutChange }: RowProps & {
  file: WorkspaceFileChange;
  /** Nothing else tells where the file is. */
  withFolder?: boolean;
}) {
  const { t: msg } = useTranslation("ui");
  const viewed = isViewed(file);
  const out = isOut(file);
  const { folder, name } = splitPath(file.path);
  return (
    <li className="group/file relative" data-left-out={out || undefined}>
      <button
        type="button"
        title={file.path}
        data-selected={file.path === current || undefined}
        aria-current={file.path === current || undefined}
        className="flex h-6.5 w-full min-w-0 cursor-pointer items-center gap-1.5 rounded-md px-2 text-left text-xs outline-none hover:bg-hover focus-visible:ring-2 focus-visible:ring-ring/60 data-selected:bg-primary/12 data-selected:text-primary"
        onClick={() => onPick(file.path)}
      >
        <FileIcon path={file.path} />
        <span className="flex min-w-0 flex-1 items-baseline gap-1.5">
          <span className={cn("min-w-0 truncate", withFolder && folder && "max-w-3/4 shrink-0", (viewed || out) && "text-muted-foreground", out && "line-through")}>{name}</span>
          {withFolder && folder ? <FolderPath path={folder} className="flex-1 text-muted-foreground" /> : null}
        </span>
        <LineCounts added={file.additions} removed={file.deletions} />
        {/* As wide as the button that covers it, so the line counts stay readable. */}
        <span className="grid w-4 shrink-0 place-items-center">
          {viewed ? <CheckIcon role="img" aria-label={msg("workspace.viewed")} className="size-3.5 text-(--color-success)" /> : <GitStatus status={file.status} />}
        </span>
      </button>
      {onOutChange ? <OutButton name={name} out={out} onClick={() => onOutChange(file, !out)} /> : null}
    </li>
  );
}

type TreeProps = {
  /** Crowded folders by path, and whether they were opened. */
  crowded: ReadonlyMap<string, { open: boolean; count: number }>;
  onToggleFolder: (folder: string) => void;
  renderFile: (path: string) => ReactNode;
};

function Folder({ node, ...tree }: TreeProps & { node: FolderNode }) {
  const crowd = tree.crowded.get(`${node.path}/`);
  const open = crowd?.open ?? true;
  const label = (
    <>
      <FolderIcon path={node.path} open={open} />
      <span className="min-w-0 flex-1 truncate">{node.name}</span>
    </>
  );
  return (
    <li>
      {crowd ? (
        <button
          type="button"
          title={node.path}
          aria-expanded={open}
          className="flex h-6.5 w-full min-w-0 cursor-pointer items-center gap-1.5 rounded-md px-2 text-left text-xs text-muted-foreground outline-none hover:bg-hover hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/60"
          onClick={() => tree.onToggleFolder(`${node.path}/`)}
        >
          {label}
          <span className="shrink-0 tabular-nums">{crowd.count}</span>
          <ChevronRightIcon aria-hidden="true" className={cn("size-3 shrink-0 transition-transform motion-reduce:transition-none", open && "rotate-90")} />
        </button>
      ) : <h3 title={node.path} className="flex h-6.5 min-w-0 items-center gap-1.5 px-2 text-xs text-muted-foreground">{label}</h3>}
      <ul className="ml-3 border-l"><Nodes nodes={node.children} open={open} {...tree} /></ul>
    </li>
  );
}

/** Folders come first. Only the files of a crowded folder can be hidden. */
function Nodes({ nodes, open, ...tree }: TreeProps & { nodes: readonly TreeNode[]; open: boolean }) {
  const files = nodes.filter((node) => node.kind === "file");
  return (
    <>
      {nodes.map((node) => (node.kind === "folder" ? <Folder key={node.path} node={node} {...tree} /> : null))}
      {files.length ? <li><Reveal open={open}><ul>{files.map(({ path }) => tree.renderFile(path))}</ul></Reveal></li> : null}
    </>
  );
}

/** All changed files, as the table of contents of the changes. */
export function ChangeList({ arrangement: { tree, groups }, openFolders, onToggleFolder, ...row }: RowProps & {
  arrangement: ChangeArrangement;
  /** Crowded folders that were opened. */
  openFolders: ReadonlySet<string>;
  onToggleFolder: (folder: string) => void;
}) {
  const { t: msg } = useTranslation("ui");
  const files = useMemo(() => new Map(groups.flatMap((group) => group.files).map((file) => [file.path, file])), [groups]);
  const crowded = useMemo(
    () => new Map(groups.flatMap((group) => (group.crowded ? [[group.folder, { open: openFolders.has(group.folder), count: group.files.length }] as const] : []))),
    [groups, openFolders],
  );
  const rootCrowd = crowded.get("");
  const renderFile = (path: string) => {
    const file = files.get(path);
    return file ? <FileRow key={path} file={file} withFolder={tree === null} {...row} /> : null;
  };
  return (
    <nav aria-label={msg("workspace.changedFiles")} className="px-1 py-1.5">
      <ul>
        {tree
          ? <Nodes nodes={tree} open={rootCrowd?.open ?? true} crowded={crowded} onToggleFolder={onToggleFolder} renderFile={renderFile} />
          : [...files.keys()].map(renderFile)}
      </ul>
    </nav>
  );
}
