import { CheckIcon, ChevronRightIcon, MinusIcon, PlusIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import type { WorkspaceFileChange } from "../../types";
import { Reveal } from "../ui/reveal";
import { FileIcon, FolderPath, GitStatus, LineCounts } from "./FileParts";
import { CROWDED_FOLDER, type ChangeGroup } from "./changeGroups";
import { splitPath } from "./fileTree";

/** All changed files by folder, as the table of contents of the changes. */
export function ChangeList({ groups, current, isViewed, isOut, openFolders, onToggleFolder, onPick, onOutChange }: {
  groups: ChangeGroup[];
  current: string | null;
  isViewed: (file: WorkspaceFileChange) => boolean;
  isOut: (file: WorkspaceFileChange) => boolean;
  /** Crowded folders that were opened. */
  openFolders: ReadonlySet<string>;
  onToggleFolder: (folder: string) => void;
  onPick: (path: string) => void;
  /** Missing for changes that are committed already. */
  onOutChange?: (file: WorkspaceFileChange, out: boolean) => void;
}) {
  return (
    <nav aria-label="Changed files" className="px-1 py-1.5">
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
                  const out = isOut(file);
                  const { name } = splitPath(file.path);
                  return (
                    <li key={file.path} className="group/file relative" data-left-out={out || undefined}>
                      <button
                        type="button"
                        title={file.path}
                        data-selected={file.path === current || undefined}
                        aria-current={file.path === current || undefined}
                        className="flex h-6.5 w-full min-w-0 cursor-pointer items-center gap-1.5 rounded-md px-2 text-left text-xs outline-none hover:bg-hover focus-visible:ring-2 focus-visible:ring-ring/60 data-selected:bg-primary/12 data-selected:text-primary"
                        onClick={() => onPick(file.path)}
                      >
                        <FileIcon path={file.path} />
                        <span className={cn("min-w-0 flex-1 truncate", (viewed || out) && "text-muted-foreground", out && "line-through")}>{name}</span>
                        <LineCounts added={file.additions} removed={file.deletions} />
                        {/* As wide as the button that covers it, so the line counts stay readable. */}
                        <span className="grid w-4 shrink-0 place-items-center">
                          {viewed ? <CheckIcon role="img" aria-label="Viewed" className="size-3.5 text-(--color-success)" /> : <GitStatus status={file.status} />}
                        </span>
                      </button>
                      {onOutChange ? (
                        <button
                          type="button"
                          aria-label={out ? `Commit ${name} too` : `Leave ${name} out of the commit`}
                          title={out ? "Commit it too" : "Leave out of the commit"}
                          className="absolute inset-y-0.5 right-1 grid w-5 cursor-pointer place-items-center rounded-sm bg-hover text-foreground opacity-0 outline-none group-hover/file:opacity-100 focus-visible:opacity-100 focus-visible:ring-2 focus-visible:ring-ring/60"
                          onClick={() => onOutChange(file, !out)}
                        >
                          {out ? <PlusIcon aria-hidden="true" className="size-3.5" /> : <MinusIcon aria-hidden="true" className="size-3.5" />}
                        </button>
                      ) : null}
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
