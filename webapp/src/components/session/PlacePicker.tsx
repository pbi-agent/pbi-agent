import { useQuery } from "@tanstack/react-query";
import { ChevronDownIcon, LaptopIcon } from "lucide-react";
import { useContext, useEffect } from "react";
import { fetchGitWorktrees } from "../../api";
import { WorkspaceHidden } from "../../hooks/workspaceHidden";
import type { GitWorktree } from "../../types";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuLabel, DropdownMenuRadioGroup, DropdownMenuSeparator, DropdownMenuSwitchItem, DropdownMenuTrigger,
} from "../ui/dropdown-menu";
import { Kbd } from "../ui/kbd";
import { PulseGrid } from "../ui/pulse-grid";
import { StatusLineItem } from "../ui/status-line";
import { WorktreeIcon } from "../WorktreeIcon";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";
import { WORKTREES } from "../workspace/useGitWork";
import { splitPath } from "../workspace/fileTree";
import { plural } from "../workspace/labels";
import { altShiftShortcut, matchesAltShift } from "./sessionShortcuts";
import { MenuChoice } from "./MenuChoice";
import type { NewSessionPlace } from "./useNewSessionPlace";

const WORKTREE_KEY = altShiftShortcut("W");

function worktreeName({ title, session_id, path }: GitWorktree): string {
  return title || (session_id ? "Untitled session" : splitPath(path).name);
}

/** Branch and changes of a folder, as far as there are any. */
function folderDetail(branch: string | null | undefined, changedFiles: number): string {
  return [branch ?? "No branch yet", ...(changedFiles ? [plural(changedFiles, "changed file")] : [])].join(" \u00b7 ");
}

/** Worktrees that are there already, to go on in one of them. */
function ExistingWorktrees({ place: { place, choose }, projectKey }: { place: NewSessionPlace; projectKey: string | null }) {
  const { data: worktrees = [] } = useQuery({ queryKey: [WORKTREES, projectKey], queryFn: fetchGitWorktrees, staleTime: 0 });
  if (!worktrees.length) return null;
  const pick = (value: string) => {
    const worktree = worktrees.find(({ path }) => path === value);
    if (worktree) choose({ kind: "existing", path: worktree.path, name: worktreeName(worktree) });
  };
  return (
    <>
      <DropdownMenuSeparator />
      <DropdownMenuLabel>Go on in a worktree</DropdownMenuLabel>
      <DropdownMenuRadioGroup value={place.kind === "existing" ? place.path : ""} onValueChange={pick} className="max-h-56 max-w-72 overflow-y-auto">
        {worktrees.map((worktree) => (
          <MenuChoice
            key={worktree.path}
            value={worktree.path}
            icon={WorktreeIcon}
            title={worktreeName(worktree)}
            detail={folderDetail(worktree.branch, worktree.changed_files)}
          />
        ))}
      </DropdownMenuRadioGroup>
    </>
  );
}

const LOOKS = {
  project: { icon: LaptopIcon, label: "Project folder" },
  new: { icon: WorktreeIcon, label: "New worktree" },
  existing: { icon: WorktreeIcon, label: "Worktree" },
} as const;

/** Chooses where a new session works. Sessions that exist keep their folder. */
export function PlacePicker({ place: work, projectKey, onDone }: {
  place: NewSessionPlace;
  projectKey: string | null;
  /** Back to the message, since that comes next. */
  onDone: () => void;
}) {
  const { place, toggle, creating } = work;
  const hidden = useContext(WorkspaceHidden);
  useEffect(() => {
    if (hidden) return;
    function onKey(event: KeyboardEvent) {
      if (!matchesAltShift(event, "W")) return;
      event.preventDefault();
      toggle();
    }
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [hidden, toggle]);
  const { icon: Icon, label } = LOOKS[place.kind];
  const name = place.kind === "existing" ? place.name : label;
  if (creating) {
    return <span role="status" className="flex h-6 items-center gap-2 px-2 text-xs font-medium text-primary"><PulseGrid /><span data-drop="5">Creating the worktree</span></span>;
  }
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <StatusLineItem aria-label={`Works in: ${name}`} aria-keyshortcuts={WORKTREE_KEY.keys} title={`Where this session works: ${name}`} className="shrink">
          <Icon aria-hidden="true" className={place.kind === "project" ? undefined : "text-primary"} />
          {/* The default is the first thing to go without saying. */}
          <span data-drop={place.kind === "project" ? "1" : "5"} data-crop="place" className="truncate">{name}</span>
          <ChevronDownIcon aria-hidden="true" data-drop="4" className="opacity-60" />
        </StatusLineItem>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        side="top"
        align="start"
        collisionPadding={12}
        aria-label="Where this session works"
        className="w-max max-w-(--radix-dropdown-menu-content-available-width)"
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          onDone();
        }}
      >
        <DropdownMenuSwitchItem checked={place.kind !== "project"} onCheckedChange={toggle} aria-label="Worktree" aria-keyshortcuts={WORKTREE_KEY.keys}>
          <WorktreeIcon aria-hidden="true" />
          Worktree
          <Kbd className="mr-2">{WORKTREE_KEY.hint}</Kbd>
        </DropdownMenuSwitchItem>
        <ExistingWorktrees place={work} projectKey={projectKey} />
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** Tells that a session has a folder of its own. */
export function WorktreeMark({ path }: { path: string }) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span role="img" aria-label="Works in its own worktree" tabIndex={0} className="inline-flex h-6 items-center rounded-md px-1 text-primary outline-none focus-visible:ring-2 focus-visible:ring-ring/60">
          <WorktreeIcon aria-hidden="true" className="size-3.5" />
        </span>
      </TooltipTrigger>
      <TooltipContent side="top" className="max-w-96 break-all">Works in its own worktree: {path}</TooltipContent>
    </Tooltip>
  );
}
