import type { WorkspaceFileChange, WorkspaceFileTreeItem } from "../../types";
import { workspaceMediaKind } from "../session/WorkspaceMediaPreview";
import { buildTree, type TreeNode } from "./fileTree";

export type ChangeGroup = {
  folder: string;
  files: WorkspaceFileChange[];
  /** So many files that they wait behind the name of the folder. */
  crowded: boolean;
};
export type ChangeGrouping = "folders" | "flat";
export type ChangeArrangement = {
  /** Folders inside each other, or null for a flat list. */
  tree: TreeNode[] | null;
  groups: ChangeGroup[];
  /** Files that start folded, because no crowded folder hides them. */
  folded: ReadonlySet<string>;
};

/** More changes than anyone reads line by line, such as a lock file. */
const LONG_READ = 800;
/** A folder with more changed files than this is most likely generated. */
const CROWDED_FOLDER = 12;

/** What the file tree knows already, for the moment before the line counts arrive. */
export function changesFromTree(items: readonly WorkspaceFileTreeItem[]): WorkspaceFileChange[] {
  return items.flatMap(({ path, git_status }) => (git_status ? [{ path, status: git_status, version: "" }] : []));
}

function groupsOf(nodes: readonly TreeNode[], folder: string, files: ReadonlyMap<string, WorkspaceFileChange>): ChangeGroup[] {
  const inner = nodes.flatMap((node) => (node.kind === "folder" ? groupsOf(node.children, `${node.path}/`, files) : []));
  const own = nodes.flatMap((node) => files.get(node.path) ?? []);
  return own.length ? [...inner, { folder, files: own, crowded: own.length > CROWDED_FOLDER }] : inner;
}

const NOTHING: ReadonlySet<string> = new Set();

/** Puts the files in one order for the list and the page, either folder by folder or as one flat list. */
export function arrangeChanges(files: readonly WorkspaceFileChange[], grouping: ChangeGrouping): ChangeArrangement {
  const tree = buildTree(files.map(({ path, status }) => ({ path, kind: "file", git_status: status })));
  const groups = groupsOf(tree, "", new Map(files.map((file) => [file.path, file])));
  if (grouping === "folders") return { tree, groups, folded: NOTHING };
  const flat = [...files].sort((left, right) => left.path.localeCompare(right.path, undefined, { sensitivity: "base", numeric: true }));
  return {
    tree: null,
    groups: flat.length ? [{ folder: "", files: flat, crowded: false }] : [],
    folded: new Set(groups.flatMap((group) => (group.crowded ? group.files.map((file) => file.path) : []))),
  };
}

export function changeSize({ additions, deletions }: WorkspaceFileChange): number {
  return (additions ?? 0) + (deletions ?? 0);
}

/** Changes worth opening right away. The others wait behind their title. */
export function opensByItself(file: WorkspaceFileChange): boolean {
  if (file.status === "D" || changeSize(file) > LONG_READ) return false;
  // Binary files have no line counts. Before those arrive, there is no version either.
  return file.additions != null || file.version === "" || workspaceMediaKind(file.path) !== null;
}

export function totals(files: readonly WorkspaceFileChange[]) {
  return files.reduce(
    (sum, { additions, deletions }) => ({ added: sum.added + (additions ?? 0), removed: sum.removed + (deletions ?? 0) }),
    { added: 0, removed: 0 },
  );
}
