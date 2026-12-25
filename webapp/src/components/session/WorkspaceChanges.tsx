import { useMemo, useState } from "react";
import type { GitFileStatus, WorkspaceFileTreeItem } from "../../types";
import { Button } from "../ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "../ui/popover";
import { StatusLineItem } from "../ui/status-line";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";

const STATUS: Record<GitFileStatus, [string, string]> = {
  M: ["Modified", "text-usage-amber"], A: ["Added", "text-usage-emerald"],
  D: ["Deleted", "text-destructive"], R: ["Renamed", "text-usage-blue"],
  U: ["Unmerged", "text-destructive"], "?": ["Untracked", "text-usage-emerald"],
};

export function WorkspaceChanges({ files, onReview }: {
  files: WorkspaceFileTreeItem[];
  onReview: (path: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const folders = useMemo(() => {
    const groups = new Map<string, { path: string; name: string; status: GitFileStatus }[]>();
    if (!open) return groups;
    for (const { path, git_status } of files) {
      if (!git_status) continue;
      const split = path.lastIndexOf("/") + 1;
      const folder = path.slice(0, split) || "./";
      const group = groups.get(folder) ?? [];
      group.push({ name: path.slice(split), path, status: git_status });
      groups.set(folder, group);
    }
    return groups;
  }, [files, open]);
  if (!files.length) return null;
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <Tooltip>
        <TooltipTrigger asChild>
          <PopoverTrigger asChild>
            <StatusLineItem aria-label={`Workspace changes (${files.length})`}>
              <span className="text-usage-amber tabular-nums">±{files.length}</span>
            </StatusLineItem>
          </PopoverTrigger>
        </TooltipTrigger>
        <TooltipContent side="top">
          {files.length === 1 ? "1 changed file" : `${files.length} changed files`}
        </TooltipContent>
      </Tooltip>
      <PopoverContent side="top" align="start" collisionPadding={12} aria-label="Workspace changes"
        className="max-h-(--radix-popover-content-available-height) max-w-(--radix-popover-content-available-width)">
        <div className="text-xs text-muted-foreground">All current Git changes, including edits outside this session.</div>
        <div className="max-h-80 overflow-y-auto">
          {[...folders].map(([folder, entries]) => (
            <details key={folder} open>
              <summary className="cursor-pointer py-1 font-mono text-xs wrap-anywhere text-muted-foreground">{folder}</summary>
              {entries.map(({ name, path, status }) => (
                <Button key={path} type="button" size="sm" variant="ghost" className="w-full justify-start"
                  aria-label={`${STATUS[status][0]} ${path}`} title={path}
                  onClick={() => { setOpen(false); onReview(path); }}>
                  <span className={STATUS[status][1]}>{status}</span><span className="truncate">{name}</span>
                </Button>
              ))}
            </details>
          ))}
        </div>
      </PopoverContent>
    </Popover>
  );
}
