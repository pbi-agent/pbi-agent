import { CheckIcon, ChevronRightIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import type { WorkspaceFileChange } from "../../types";
import { Reveal } from "../ui/reveal";
import { FileIcon, FolderPath, GitStatus, LineCounts } from "./FileParts";
import { CROWDED_FOLDER, type ChangeGroup } from "./changeGroups";
import { splitPath } from "./fileTree";

/** All changed files by folder, as the table of contents of the changes. */
export function ChangeList({ groups, current, isViewed, openFolders, onToggleFolder, onPick }: {
  groups: ChangeGroup[];
  current: string | null;
  isViewed: (file: WorkspaceFileChange) => boolean;
  /** Crowded folders that were opened. */
  openFolders: ReadonlySet<string>;
  onToggleFolder: (folder: string) => void;
  onPick: (path: string) => void;
}) {
  return (
    <nav aria-label="Changed files" className="size-full overflow-x-hidden overflow-y-auto px-1 py-1.5">
      {groups.map(({ folder, files }) => {
        const crowded = files.length > CROWDED_FOLDER;
        const open = !crowded || openFolders.has(folder);
        const title = <FolderPath path={folder || "./"} className="flex-1" />;
        return (
          <section key={folder} aria-label={folder || "Workspace folder"} className="pb-1.5">
            {crowded ? (
              <button
                type="button"
                aria-expanded={open}
                className="flex h-6 w-full min-w-0 cursor-pointer items-center gap-1 rounded-md px-1 text-left text-xs text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/60"
                onClick={() => onToggleFolder(folder)}
              >
                <ChevronRightIcon aria-hidden="true" className={cn("size-3 shrink-0 transition-transform motion-reduce:transition-none", open && "rotate-90")} />
                {title}
                <span className="shrink-0 tabular-nums">{files.length}</span>
              </button>
            ) : <h3 className="flex h-6 items-center px-2 text-xs text-muted-foreground">{title}</h3>}
            <Reveal open={open}>
              <ul>
                {files.map((file) => {
                  const viewed = isViewed(file);
                  return (
                    <li key={file.path}>
                      <button
                        type="button"
                        title={file.path}
                        data-selected={file.path === current || undefined}
                        aria-current={file.path === current || undefined}
                        className="flex h-6.5 w-full min-w-0 cursor-pointer items-center gap-1.5 rounded-md px-2 text-left text-xs outline-none hover:bg-hover focus-visible:ring-2 focus-visible:ring-ring/60 data-selected:bg-primary/12 data-selected:text-primary"
                        onClick={() => onPick(file.path)}
                      >
                        <FileIcon path={file.path} />
                        <span className={cn("min-w-0 flex-1 truncate", viewed && "text-muted-foreground")}>{splitPath(file.path).name}</span>
                        <LineCounts added={file.additions} removed={file.deletions} />
                        {viewed ? <CheckIcon role="img" aria-label="Viewed" className="size-3.5 shrink-0 text-(--color-success)" /> : <GitStatus status={file.status} />}
                      </button>
                    </li>
                  );
                })}
              </ul>
            </Reveal>
          </section>
        );
      })}
    </nav>
  );
}
