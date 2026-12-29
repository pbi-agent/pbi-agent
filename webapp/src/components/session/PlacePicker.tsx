import { useTranslation } from "react-i18next";
import { countLabel } from "@/i18n/format";
import { msg } from "@/i18n";
import { useQuery } from "@tanstack/react-query";
import { CheckIcon, ChevronDownIcon, GitBranchIcon, GitCommitHorizontalIcon } from "lucide-react";
import { useContext, useEffect, useId } from "react";
import { fetchGitWorktrees } from "../../api";
import { WorkspaceHidden } from "../../hooks/workspaceHidden";
import type { GitWorktree } from "../../types";
import { Kbd } from "../ui/kbd";
import { Popover, PopoverContent, PopoverTrigger } from "../ui/popover";
import { PulseGrid } from "../ui/pulse-grid";
import { StatusLineItem } from "../ui/status-line";
import { Switch } from "../ui/switch";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";
import { WorktreeIcon } from "../WorktreeIcon";
import { BranchList, Distance } from "../workspace/BranchSwitcher";
import { MiddleCrop } from "../workspace/MiddleCrop";
import { PickText } from "../workspace/PickList";
import { splitPath } from "../workspace/fileTree";
import { BRANCHES_KEY, useBranchSwitcher } from "../workspace/switcherPlace";
import { WORKTREES, useGitWork } from "../workspace/useGitWork";
import { BaseList } from "./BasePicker";
import { altShiftShortcut, matchesAltShift } from "./sessionShortcuts";
import type { NewSessionPlace } from "./useNewSessionPlace";
import type { useSessionWorkspace } from "./useSessionWorkspace";

const WORKTREE_KEY = altShiftShortcut("W");

function worktreeName({ title, session_id, path }: GitWorktree): string {
  return title || (session_id ? msg("session.untitledSession") : splitPath(path).name);
}

/** Branch and changes of a folder, as far as there are any. */
function folderDetail(branch: string | null | undefined, changedFiles: number): string {
  return [branch ?? msg("session.noBranchYet"), ...(changedFiles ? [countLabel(changedFiles, "changedFile")] : [])].join(" \u00b7 ");
}

/** Worktrees that are there already, to go on in one of them. */
function ExistingWorktrees({ place: { place, choose }, projectKey, onPicked }: {
  place: NewSessionPlace;
  projectKey: string | null;
  onPicked: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  const { data: worktrees = [] } = useQuery({ queryKey: [WORKTREES, projectKey], queryFn: fetchGitWorktrees, staleTime: 0 });
  if (!worktrees.length) return null;
  return (
    <div className="mt-1 border-t pt-2">
      <p className="px-2 pb-1 text-xs font-medium text-muted-foreground">{msg("session.goOnInAWorktree")}</p>
      <div role="radiogroup" aria-label={msg("session.goOnInAWorktree")} className="flex max-h-48 flex-col overflow-y-auto">
        {worktrees.map((worktree) => {
          const selected = place.kind === "existing" && place.path === worktree.path;
          const title = worktreeName(worktree);
          const detail = folderDetail(worktree.branch, worktree.changed_files);
          return (
            <button
              key={worktree.path}
              type="button"
              role="radio"
              aria-checked={selected}
              onClick={() => {
                choose({ kind: "existing", path: worktree.path, name: title });
                onPicked();
              }}
              className="flex w-full min-w-0 cursor-pointer items-center gap-2.5 rounded-md px-2 py-1.5 text-left hover:bg-hover [&_svg]:size-3.5 [&_svg]:shrink-0"
            >
              {selected ? <CheckIcon aria-hidden="true" className="text-primary" /> : <WorktreeIcon aria-hidden="true" className="text-muted-foreground" />}
              <PickText title={title} detail={detail} />
            </button>
          );
        })}
      </div>
    </div>
  );
}

/** Worktree toggle and existing worktrees at the bottom of the branch selector. */
function WorktreeFooter({ place: work, projectKey, onPicked }: {
  place: NewSessionPlace;
  projectKey: string | null;
  onPicked: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  const switchId = useId();
  const { place, toggle } = work;
  const checked = place.kind !== "project";
  return (
    <div className="-mx-2.5 flex flex-col gap-1 border-t px-2.5 pt-2">
      <label
        htmlFor={switchId}
        className="flex min-h-8 cursor-pointer items-center gap-2 rounded-md px-2 py-1 text-sm select-none hover:bg-hover [&_svg]:size-3.5 [&_svg]:shrink-0"
      >
        <WorktreeIcon aria-hidden="true" className={checked ? "text-primary" : "text-muted-foreground"} />
        <span className="font-medium">{msg("session.worktree")}</span>
        <Kbd>{WORKTREE_KEY.hint}</Kbd>
        <Switch
          id={switchId}
          checked={checked}
          onCheckedChange={toggle}
          aria-label={msg("session.worktree")}
          aria-keyshortcuts={WORKTREE_KEY.keys}
          className="ml-auto"
        />
      </label>
      <ExistingWorktrees place={work} projectKey={projectKey} onPicked={onPicked} />
    </div>
  );
}

/** Tells that a new worktree is being created for the session. */
export function CreatingWorktree() {
  const { t: msg } = useTranslation("ui");
  return (
    <span role="status" className="flex h-6 items-center gap-2 px-2 text-xs font-medium text-primary">
      <PulseGrid />
      <span data-drop="5">{msg("session.creatingTheWorktree")}</span>
    </span>
  );
}

function useWorktreeShortcut(enabled: boolean, toggle: () => void) {
  useEffect(() => {
    if (!enabled) return;
    function onKey(event: KeyboardEvent) {
      if (!matchesAltShift(event, "W")) return;
      event.preventDefault();
      toggle();
    }
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [enabled, toggle]);
}

function NewWorktreeTrigger({ from }: { from: string }) {
  const { t: msg } = useTranslation("ui");
  return (
    <PopoverTrigger asChild>
      <StatusLineItem
        aria-label={msg("session.startsFrom", { value0: from })}
        aria-keyshortcuts={BRANCHES_KEY.keys}
        title={msg("session.theWorktreeStartsFrom", { value0: from, value1: BRANCHES_KEY.hint })}
        className="max-w-full shrink"
      >
        <WorktreeIcon aria-hidden="true" className="text-primary" />
        <span data-drop="8">{msg("session.from")}</span>
        <MiddleCrop text={from} />
        <ChevronDownIcon aria-hidden="true" data-drop="4" className="opacity-60" />
      </StatusLineItem>
    </PopoverTrigger>
  );
}

function BranchPlaceTrigger({ branch, detachedHead, existingName, sync }: {
  branch: string | null | undefined;
  detachedHead: string | null | undefined;
  existingName: string | null;
  sync: { ahead: number; behind: number } | undefined;
}) {
  const { t: msg } = useTranslation("ui");
  const name = branch ?? msg("workspace.noBranch");
  const where = branch ?? msg("workspace.noBranchAt", { value0: detachedHead?.slice(0, 7) });
  const branchTitle = msg("workspace.branches", { value0: where, value1: BRANCHES_KEY.hint });
  const title = existingName ? [existingName, branchTitle].join(" \u00b7 ") : branchTitle;
  const BranchIcon = existingName ? WorktreeIcon : branch ? GitBranchIcon : GitCommitHorizontalIcon;
  return (
    <PopoverTrigger asChild>
      <StatusLineItem
        aria-label={branch ? msg("workspace.branch", { value0: name }) : name}
        aria-keyshortcuts={BRANCHES_KEY.keys}
        title={title}
        className="max-w-full shrink"
      >
        <BranchIcon aria-hidden="true" className={existingName ? "text-primary" : undefined} />
        <MiddleCrop text={name} />
        {sync ? <Distance ahead={sync.ahead} behind={sync.behind} /> : null}
      </StatusLineItem>
    </PopoverTrigger>
  );
}

/** Chooses the branch and whether a new session works in a worktree. */
export function PlacePicker({ place: work, workspace, onDone }: {
  place: NewSessionPlace;
  workspace: Pick<ReturnType<typeof useSessionWorkspace>, "workspaceQueryKey" | "projectKey" | "tree">;
  /** Back to the message, since that comes next. */
  onDone: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  const { available, place, toggle } = work;
  const { tree } = workspace;
  const { place: openPlace, moving, open, close } = useBranchSwitcher();
  const { history } = useGitWork(workspace, false);
  const hidden = useContext(WorkspaceHidden);

  useWorktreeShortcut(!hidden && available, toggle);

  const branch = tree?.git_branch;
  const isNewWorktree = available && place.kind === "new";
  if (!isNewWorktree && (!tree?.git_repository || (!branch && !tree.git_detached_head))) return null;

  const existingName = available && place.kind === "existing" ? place.name : null;
  const from = isNewWorktree
    ? (place.base ?? branch ?? tree?.git_detached_head?.slice(0, 7) ?? msg("shared.here"))
    : "";

  return (
    <Popover open={openPlace === "chat"} onOpenChange={(next) => (next ? open("chat") : close())}>
      {isNewWorktree
        ? <NewWorktreeTrigger from={from} />
        : <BranchPlaceTrigger branch={branch} detachedHead={tree?.git_detached_head} existingName={existingName} sync={history?.sync} />}
      <PopoverContent
        side="top"
        align="start"
        collisionPadding={12}
        aria-label={isNewWorktree ? msg("session.startFrom") : msg("common.branches")}
        className="w-104 max-w-(--radix-popover-content-available-width)"
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          onDone();
        }}
      >
        {isNewWorktree
          ? <BaseList place={work} base={place.base} workspace={workspace} onPicked={close} />
          : <BranchList key={String(moving)} workspace={workspace} history={history} moving={moving} onDone={close} />}
        {available && !moving ? <WorktreeFooter place={work} projectKey={workspace.projectKey} onPicked={close} /> : null}
      </PopoverContent>
    </Popover>
  );
}

/** Tells that a session has a folder of its own. */
export function WorktreeMark({ path }: { path: string }) {
  const { t: msg } = useTranslation("ui");
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span role="img" aria-label={msg("session.worksInItsOwnWorktree")} tabIndex={0} className="inline-flex h-6 items-center rounded-md px-1 text-primary outline-none focus-visible:ring-2 focus-visible:ring-ring/60">
          <WorktreeIcon aria-hidden="true" className="size-3.5" />
        </span>
      </TooltipTrigger>
      <TooltipContent side="top" className="max-w-96 break-all">{msg("session.worktreeLocation")} {path}</TooltipContent>
    </Tooltip>
  );
}
