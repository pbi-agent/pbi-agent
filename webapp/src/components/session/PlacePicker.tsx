import { useQuery } from "@tanstack/react-query";
import { ChevronDownIcon, FolderGit2Icon, FolderIcon, FolderPlusIcon } from "lucide-react";
import { useContext, useEffect, useRef, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { fetchGitWorktrees, fetchWorkspaceFileTree } from "../../api";
import { settingsUrl } from "../../hooks/useSettingsDialog";
import { WorkspaceHidden } from "../../hooks/workspaceHidden";
import type { GitWorktree } from "../../types";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "../ui/dropdown-menu";
import { Kbd } from "../ui/kbd";
import { PulseGrid } from "../ui/pulse-grid";
import { StatusLineItem } from "../ui/status-line";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";
import { WORKTREES } from "../workspace/useGitWork";
import { splitPath } from "../workspace/fileTree";
import { plural } from "../workspace/labels";
import { altShiftShortcut, matchesAltShift } from "./sessionShortcuts";
import type { NewSessionPlace } from "./useNewSessionPlace";
import { workspaceFileTreeQueryKey } from "./workspaceFileTreeQueries";

const WORKTREE_KEY = altShiftShortcut("W");
const PROJECT = "project";
const NEW = "new";

function worktreeName({ title, session_id, path }: GitWorktree): string {
  return title || (session_id ? "Untitled session" : splitPath(path).name);
}

/** Branch and changes of a folder, as far as there are any. */
function folderDetail(branch: string | null | undefined, changedFiles: number): string {
  return [branch ?? "No branch yet", ...(changedFiles ? [plural(changedFiles, "changed file")] : [])].join(" \u00b7 ");
}

function PlaceItem({ value, icon: Icon, title, detail, children }: {
  value: string;
  icon: typeof FolderIcon;
  title: string;
  detail: string;
  children?: ReactNode;
}) {
  return (
    <DropdownMenuRadioItem value={value}>
      <Icon aria-hidden="true" />
      <span className="min-w-0 flex-1">
        <span className="block truncate font-medium">{title}</span>
        <span className="block text-xs text-muted-foreground">{detail}</span>
      </span>
      {children}
    </DropdownMenuRadioItem>
  );
}

function Places({ place: { place, choose }, projectKey }: { place: NewSessionPlace; projectKey: string | null }) {
  const { data: project } = useQuery({
    queryKey: workspaceFileTreeQueryKey(projectKey),
    queryFn: () => fetchWorkspaceFileTree(projectKey),
    staleTime: Infinity,
  });
  const { data: worktrees = [] } = useQuery({ queryKey: [WORKTREES, projectKey], queryFn: fetchGitWorktrees, staleTime: 0 });
  const changedFiles = project?.items.filter((item) => item.git_status != null).length ?? 0;
  const staying = changedFiles ? ` ${plural(changedFiles, "changed file")} ${changedFiles === 1 ? "stays" : "stay"} here.` : "";
  const pick = (value: string) => {
    if (value === PROJECT) choose({ kind: "project" });
    else if (value === NEW) choose({ kind: "new", base: null });
    else {
      const worktree = worktrees.find(({ path }) => path === value);
      if (worktree) choose({ kind: "existing", path: worktree.path, name: worktreeName(worktree) });
    }
  };
  return (
    <DropdownMenuRadioGroup value={place.kind === "existing" ? place.path : place.kind} onValueChange={pick}>
      <PlaceItem value={PROJECT} icon={FolderIcon} title="Project folder" detail={folderDetail(project?.git_branch, changedFiles)} />
      <PlaceItem value={NEW} icon={FolderPlusIcon} title="New worktree" detail={`A clean copy.${staying}`}>
        <Kbd>{WORKTREE_KEY.hint}</Kbd>
      </PlaceItem>
      {worktrees.length ? (
        <>
          <DropdownMenuSeparator />
          <DropdownMenuLabel>Go on in a worktree</DropdownMenuLabel>
          <div className="max-h-56 overflow-y-auto">
            {worktrees.map((worktree) => (
              <PlaceItem
                key={worktree.path}
                value={worktree.path}
                icon={FolderGit2Icon}
                title={worktreeName(worktree)}
                detail={folderDetail(worktree.branch, worktree.changed_files)}
              />
            ))}
          </div>
        </>
      ) : null}
    </DropdownMenuRadioGroup>
  );
}

const LOOKS = {
  project: { icon: FolderIcon, label: "Project folder" },
  new: { icon: FolderPlusIcon, label: "New worktree" },
  existing: { icon: FolderGit2Icon, label: "Worktree" },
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
  const leaving = useRef(false);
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
          <span data-drop="5" data-crop="place" className="truncate">{name}</span>
          <ChevronDownIcon aria-hidden="true" data-drop="4" className="opacity-60" />
        </StatusLineItem>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        side="top"
        align="start"
        collisionPadding={12}
        aria-label="Where this session works"
        className="w-88 max-w-(--radix-dropdown-menu-content-available-width)"
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          if (!leaving.current) onDone();
          leaving.current = false;
        }}
      >
        <Places place={work} projectKey={projectKey} />
        <DropdownMenuSeparator />
        <DropdownMenuItem asChild onSelect={() => { leaving.current = true; }}>
          <Link to={settingsUrl("new-sessions")} className="text-muted-foreground">Change the default</Link>
        </DropdownMenuItem>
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
          <FolderGit2Icon aria-hidden="true" className="size-3.5" />
        </span>
      </TooltipTrigger>
      <TooltipContent side="top" className="max-w-96 break-all">Works in its own worktree: {path}</TooltipContent>
    </Tooltip>
  );
}
