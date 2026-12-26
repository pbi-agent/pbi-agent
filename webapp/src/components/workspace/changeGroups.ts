import type { WorkspaceFileChange, WorkspaceFileTreeItem } from "../../types";
import { workspaceMediaKind } from "../session/WorkspaceMediaPreview";
import { splitPath } from "./fileTree";

export type ChangeGroup = { folder: string; files: WorkspaceFileChange[] };

/** More changes than anyone reads line by line, such as a lock file. */
const LONG_READ = 800;
/** A folder with more changed files than this is most likely generated. */
export const CROWDED_FOLDER = 12;

/** What the file tree knows already, for the moment before the line counts arrive. */
export function changesFromTree(items: readonly WorkspaceFileTreeItem[]): WorkspaceFileChange[] {
  return items.flatMap(({ path, git_status }) => (git_status ? [{ path, status: git_status, version: "" }] : []));
}

/** Files that share a folder follow each other, in the order the folders first appear. */
export function groupByFolder(files: readonly WorkspaceFileChange[]): ChangeGroup[] {
  const groups = new Map<string, ChangeGroup>();
  for (const file of [...files].sort((left, right) => left.path.localeCompare(right.path, undefined, { sensitivity: "base" }))) {
    const { folder } = splitPath(file.path);
    const group = groups.get(folder) ?? { folder, files: [] };
    group.files.push(file);
    groups.set(folder, group);
  }
  return [...groups.values()];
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
