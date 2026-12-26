import { ChevronDownIcon, FolderGit2Icon, FolderIcon } from "lucide-react";
import { useContext, useEffect, useId } from "react";
import { Link } from "react-router-dom";
import { settingsUrl } from "../../hooks/useSettingsDialog";
import { WorkspaceHidden } from "../../hooks/workspaceHidden";
import { Field, FieldLabel } from "../ui/field";
import { Input } from "../ui/input";
import { Kbd } from "../ui/kbd";
import { Popover, PopoverContent, PopoverTrigger } from "../ui/popover";
import { Segmented, SegmentedItem } from "../ui/segmented";
import { StatusLineItem } from "../ui/status-line";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";
import { plural } from "../workspace/labels";
import { altShiftShortcut, matchesAltShift } from "./sessionShortcuts";
import type { NewSessionPlace } from "./useNewSessionPlace";

const WORKTREE_KEY = altShiftShortcut("W");

function WorktreeOptions({ place }: { place: NewSessionPlace }) {
  const { sync, changedFiles } = place;
  const id = useId();
  const main = sync?.main ?? null;
  const here = sync?.branch ?? null;
  return (
    <>
      <Field>
        <FieldLabel htmlFor={id}>Branch</FieldLabel>
        <Input
          id={id}
          value={place.branch}
          placeholder="Named after your first message"
          autoComplete="off"
          spellCheck={false}
          onChange={(event) => place.change({ branch: event.target.value })}
        />
      </Field>
      {main !== null && here !== null && main !== here ? (
        <div className="flex items-center justify-between gap-3">
          <span className="font-medium">Start from</span>
          <Segmented aria-label="Start from" className="min-w-0 shrink" value={place.start} onValueChange={(start) => place.change({ start })}>
            <SegmentedItem value="here" className="min-w-0"><span className="truncate">{here}</span></SegmentedItem>
            <SegmentedItem value="main" className="min-w-0"><span className="truncate">{main}</span></SegmentedItem>
          </Segmented>
        </div>
      ) : null}
      {changedFiles ? (
        <p className="text-xs text-muted-foreground">
          {plural(changedFiles, "changed file")} that {changedFiles === 1 ? "is" : "are"} not committed {changedFiles === 1 ? "stays" : "stay"} in the project folder.
        </p>
      ) : null}
    </>
  );
}

/** Chooses where a new session works. Sessions that exist keep their folder. */
export function PlacePicker({ place }: { place: NewSessionPlace }) {
  const { worktree, change } = place;
  const hidden = useContext(WorkspaceHidden);
  useEffect(() => {
    if (hidden) return;
    function onKey(event: KeyboardEvent) {
      if (!matchesAltShift(event, "W")) return;
      event.preventDefault();
      change({ worktree: !worktree });
    }
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [change, hidden, worktree]);
  const Icon = worktree ? FolderGit2Icon : FolderIcon;
  const label = worktree ? "New worktree" : "Project folder";
  return (
    <Popover>
      <PopoverTrigger asChild>
        <StatusLineItem aria-label={`Works in: ${label}`} aria-keyshortcuts={WORKTREE_KEY.keys} title={`Where this session works (${WORKTREE_KEY.hint})`}>
          <Icon aria-hidden="true" className={worktree ? "text-primary" : undefined} />
          <span className="hidden @md/chat:inline">{label}</span>
          <ChevronDownIcon aria-hidden="true" className="opacity-60" />
        </StatusLineItem>
      </PopoverTrigger>
      <PopoverContent side="top" align="start" collisionPadding={12} aria-label="Where this session works" className="w-88 max-w-(--radix-popover-content-available-width)">
        <div className="flex flex-col gap-3">
        <div className="flex items-center gap-2">
          <Segmented aria-label="Work in" value={worktree ? "worktree" : "project"} onValueChange={(value) => change({ worktree: value === "worktree" })}>
            <SegmentedItem value="project"><FolderIcon aria-hidden="true" />Project folder</SegmentedItem>
            <SegmentedItem value="worktree"><FolderGit2Icon aria-hidden="true" />Git worktree</SegmentedItem>
          </Segmented>
          <Kbd className="ml-auto">{WORKTREE_KEY.hint}</Kbd>
        </div>
        <p className="text-xs text-muted-foreground">
          {worktree
            ? "A copy of the project on its own branch. Its files, changes and terminal stay apart from everything else."
            : "Works on the files that you have open, on the branch they are on."}
        </p>
        {worktree ? <WorktreeOptions place={place} /> : null}
        <Link to={settingsUrl("new-sessions")} className="self-start text-xs text-muted-foreground underline-offset-4 hover:text-foreground hover:underline">
          Change the default
        </Link>
        </div>
      </PopoverContent>
    </Popover>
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
