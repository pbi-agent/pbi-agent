import { msg } from "@/i18n";
import type { GitFileStatus, WorkspaceFileTreeItem } from "../../types";

export type FileNode = { kind: "file"; name: string; path: string; status: GitFileStatus | null; image: boolean };
export type FolderNode = {
  kind: "folder";
  /** Holds a chain such as `src/app` when each folder has nothing but the next one. */
  name: string;
  path: string;
  children: TreeNode[];
  changed: number;
};
export type TreeNode = FileNode | FolderNode;

export const STATUS_INFO: Record<GitFileStatus, { label: string; className: string }> = {
  M: { get label() { return msg("workspace.modified"); }, className: "text-usage-amber" },
  A: { get label() { return msg("common.added"); }, className: "text-usage-emerald" },
  D: { get label() { return msg("workspace.deleted"); }, className: "text-destructive" },
  R: { get label() { return msg("workspace.renamed"); }, className: "text-usage-blue" },
  U: { get label() { return msg("workspace.unmerged"); }, className: "text-destructive" },
  "?": { get label() { return msg("workspace.untracked"); }, className: "text-usage-emerald" },
};

export function splitPath(path: string): { folder: string; name: string } {
  const cut = path.lastIndexOf("/") + 1;
  return { folder: path.slice(0, cut), name: path.slice(cut) };
}

/** Every folder that has to be open for `path` to show. */
export function parentFolders(path: string): string[] {
  const parts = path.split("/");
  return parts.slice(1).map((_, index) => parts.slice(0, index + 1).join("/"));
}

function finish(folder: FolderNode): FolderNode {
  folder.children = folder.children.map((child) => {
    if (child.kind === "file") return child;
    const inner = finish(child);
    const [only] = inner.children;
    return inner.children.length === 1 && only.kind === "folder"
      ? { ...only, name: `${inner.name}/${only.name}` }
      : inner;
  });
  folder.children.sort((left, right) => (
    left.kind !== right.kind
      ? left.kind === "folder" ? -1 : 1
      : left.name.localeCompare(right.name, undefined, { sensitivity: "base", numeric: true })
  ));
  folder.changed = folder.children.reduce(
    (sum, child) => sum + (child.kind === "folder" ? child.changed : child.status ? 1 : 0),
    0,
  );
  return folder;
}

export function buildTree(items: readonly WorkspaceFileTreeItem[]): TreeNode[] {
  const root: FolderNode = { kind: "folder", name: "", path: "", children: [], changed: 0 };
  const folders = new Map([["", root]]);
  function folderAt(path: string): FolderNode {
    const known = folders.get(path);
    if (known) return known;
    const { folder: parent, name } = splitPath(path);
    const folder: FolderNode = { kind: "folder", name, path, children: [], changed: 0 };
    folders.set(path, folder);
    folderAt(parent.slice(0, -1)).children.push(folder);
    return folder;
  }
  for (const { path, kind, git_status } of items) {
    const { folder, name } = splitPath(path);
    if (!name) continue;
    folderAt(folder.slice(0, -1)).children.push({
      kind: "file", name, path, status: git_status ?? null, image: kind === "image",
    });
  }
  return finish(root).children;
}
