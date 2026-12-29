import { useTranslation } from "react-i18next";
import { countLabel } from "@/i18n/format";
import { useQuery } from "@tanstack/react-query";
import { CheckIcon, CloudIcon, GitBranchIcon, GitCommitHorizontalIcon, PlusIcon } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { cn } from "@/lib/utils";
import { timeAgo } from "@/lib/timeAgo";
import { createBranch, deleteMergedBranches, fetchGitBranches, moveToBranch, switchBranch } from "../../api";
import type { GitActionResult, GitBranch, GitError, GitHistory } from "../../types";
import type { useSessionWorkspace } from "../session/useSessionWorkspace";
import { Button } from "../ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "../ui/popover";
import { StatusLineItem } from "../ui/status-line";
import { MiddleCrop } from "./MiddleCrop";
import { PickList, PickText } from "./PickList";
import { branchChoices, branchName, nameFromTitle, type BranchChoice } from "./branchChoices";
import { BRANCHES_KEY, useBranchSwitcher, type SwitcherPlace } from "./switcherPlace";
import { splitPath } from "./fileTree";
import { BRANCHES, useGitWork } from "./useGitWork";

type Workspace = Pick<ReturnType<typeof useSessionWorkspace>, "workspaceQueryKey" | "tree">;

/** Commits on their way in either direction. */
export function Distance({ ahead, behind }: { ahead: number; behind: number }) {
  const { t: msg } = useTranslation("ui");
  if (!ahead && !behind) return null;
  return (
    <span className="ml-1 flex shrink-0 gap-2 text-muted-foreground tabular-nums">
      {ahead ? <span title={msg("workspace.onlyHere", { value0: countLabel(ahead, "commit") })}><span className="mr-1">{"\u2191"}</span>{ahead}</span> : null}
      {behind ? <span title={countLabel(behind, "newCommit")}><span className="mr-1">{"\u2193"}</span>{behind}</span> : null}
    </span>
  );
}

function BranchText({ branch }: { branch: GitBranch }) {
  const { t: msg } = useTranslation("ui");
  const detail = branch.session_id ? msg("workspace.openInAnotherSession") : branch.in_project ? msg("workspace.openInTheProjectFolder") : branch.folder ? msg("workspace.openIn", { value0: branch.folder }) : `${branch.title}, ${timeAgo(branch.date)}`;
  return (
    <>
      <PickText title={branch.name} detail={detail} />
      <span className="flex shrink-0 items-center gap-2 text-xs">
        {branch.waiting ? <span className="text-(--color-warning)">{msg("workspace.filesWaiting")}</span> : null}
        {branch.remote ? <span className="text-muted-foreground">{branch.remote}</span> : null}
        <Distance ahead={branch.ahead} behind={branch.behind} />
      </span>
    </>
  );
}

function ChoiceText({ choice }: { choice: BranchChoice }) {
  const { t: msg } = useTranslation("ui");
  const Icon = choice.kind !== "go" ? PlusIcon : choice.branch.current ? CheckIcon : choice.branch.remote ? CloudIcon : GitBranchIcon;
  return (
    <>
      <Icon aria-hidden="true" className={cn(choice.kind === "go" && !choice.branch.current && "text-muted-foreground")} />
      {choice.kind === "go"
        ? <BranchText branch={choice.branch} />
        : <PickText title={msg("workspace.create", { value0: choice.name })} detail={choice.kind === "move" ? msg("workspace.takesYourCommitsWithIt") : msg("workspace.from", { value0: choice.from })} />}
    </>
  );
}

/** Asks what happens to changed files that cannot come along. */
function LeaveFiles({ files, branch, target, disabled, onLeave, onStay }: {
  files: string[];
  branch: string | null;
  target: string;
  disabled: boolean;
  onLeave: () => void;
  onStay: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  const what = files.length === 1 ? splitPath(files[0]).name : countLabel(files.length, "changedFile");
  return (
    <div className="flex flex-col gap-2 p-1">
      <div>
        <p className="font-medium">{what} {countLabel(files.length, "different")} {target}</p>
        <p className="text-xs text-muted-foreground">{msg("workspace.yourChangesCannotComeAlong")}</p>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button type="button" size="sm" autoFocus disabled={disabled} onClick={onLeave}>{msg("workspace.leaveMyFilesHere")}</Button>
        <Button type="button" size="sm" variant="ghost" disabled={disabled} onClick={onStay}>{msg("workspace.stay")}</Button>
      </div>
      <p className="text-xs text-muted-foreground">{msg("workspace.allYourChangedFilesThenWaitOn")} {branch ?? msg("workspace.thisBranch")} {msg("workspace.untilYouComeBack")}</p>
    </div>
  );
}

/** Title of the latest commit that says what the work is about. */
function ownTitle(history: GitHistory | undefined): string {
  return history?.commits.find((commit) => commit.local && !commit.title.startsWith("Merge "))?.title ?? "";
}

type Question = { files: string[]; target: string; leave: () => Promise<GitActionResult> };

export function BranchList({ workspace, history, moving, onDone }: {
  workspace: Workspace;
  history: GitHistory | undefined;
  moving: boolean;
  onDone: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  const { workspaceQueryKey, tree } = workspace;
  const current = tree?.git_branch ?? null;
  const { run, running } = useGitWork(workspace, false);
  const navigate = useNavigate();
  const [query, setQuery] = useState(() => (moving ? nameFromTitle(ownTitle(history)) : ""));
  const [question, setQuestion] = useState<Question | null>(null);
  const [error, setError] = useState<GitError | null>(null);
  const { data, error: loadError } = useQuery({
    queryKey: [BRANCHES, workspaceQueryKey],
    queryFn: () => fetchGitBranches(workspaceQueryKey),
  });
  const listed = data ?? { main: null, branches: [] };
  const choices: BranchChoice[] = moving
    ? (branchName(query) ? [{ kind: "move", key: "move", name: branchName(query) }] : [])
    : branchChoices(listed, current, query);
  const merged = listed.branches.filter((branch) => branch.merged).length;

  async function act(action: () => Promise<GitActionResult>, ask?: Omit<Question, "files">) {
    if (running) return;
    setError(null);
    const result = await run(action);
    if (result.error?.reason === "clash" && ask) setQuestion({ ...ask, files: result.error.files ?? [] });
    else if (result.error) {
      setQuestion(null);
      setError(result.error);
    } else {
      if (result.note) toast(result.note);
      onDone();
    }
  }

  function choose(choice: BranchChoice) {
    if (choice.kind === "move") {
      const { name } = choice;
      // Commits that are on no branch have none to be taken off.
      void act(() => (current === null ? createBranch(workspaceQueryKey, name, "here") : moveToBranch(workspaceQueryKey, name)));
    } else if (choice.kind === "create") {
      const { name, start, from } = choice;
      void act(() => createBranch(workspaceQueryKey, name, start), { target: from, leave: () => createBranch(workspaceQueryKey, name, start, true) });
    } else if (choice.branch.current) {
      onDone();
    } else if (choice.branch.session_id) {
      onDone();
      void navigate(`/sessions/${encodeURIComponent(choice.branch.session_id)}`);
    } else {
      const { name } = choice.branch;
      void act(() => switchBranch(workspaceQueryKey, name), { target: name, leave: () => switchBranch(workspaceQueryKey, name, true) });
    }
  }

  if (question) {
    return (
      <LeaveFiles
        files={question.files}
        target={question.target}
        branch={current}
        disabled={running}
        onLeave={() => void act(question.leave)}
        onStay={() => setQuestion(null)}
      />
    );
  }
  return (
    <>
      <PickList
        label={moving ? msg("workspace.nameOfTheNewBranch") : msg("workspace.findOrCreateABranch")}
        listLabel={msg("common.branches")}
        query={query}
        onQuery={setQuery}
        items={choices}
        busy={running}
        isFaint={(choice) => choice.kind === "go" && Boolean(choice.branch.folder) && !choice.branch.session_id}
        onPick={choose}
      >
        {(choice) => <ChoiceText choice={choice} />}
      </PickList>
      {error || loadError ? (
        <div role="alert" className="text-xs">
          <p className="text-destructive">{error?.message ?? loadError?.message}</p>
          {error?.output ? <pre className="mt-1 max-h-32 overflow-auto font-mono whitespace-pre-wrap text-muted-foreground">{error.output}</pre> : null}
        </div>
      ) : null}
      {merged && !query && !moving ? (
        <div className="-mx-2.5 flex items-center justify-between gap-2 border-t px-2.5 pt-2 text-xs text-muted-foreground">
          <span>{countLabel(merged, "branch")} {msg("workspace.alreadyIn")} {listed.main}</span>
          <Button type="button" size="xs" variant="ghost" disabled={running} onClick={() => void act(() => deleteMergedBranches(workspaceQueryKey))}>{msg("common.delete")}</Button>
        </div>
      ) : null}
    </>
  );
}

/** Name of the branch. It opens the way to all others. */
export function BranchSwitcher({ workspace, place }: { workspace: Workspace; place: SwitcherPlace }) {
  const { t: msg } = useTranslation("ui");
  const { tree } = workspace;
  const { place: openPlace, moving, open, close } = useBranchSwitcher();
  const { history } = useGitWork(workspace, false);
  const branch = tree?.git_branch;
  if (!tree?.git_repository) return null;
  if (!branch && !tree.git_detached_head) return null;
  const name = branch ?? msg("workspace.noBranch");
  const where = branch ?? msg("workspace.noBranchAt", { value0: tree.git_detached_head?.slice(0, 7) });
  const Icon = branch ? GitBranchIcon : GitCommitHorizontalIcon;
  return (
    <Popover open={openPlace === place} onOpenChange={(next) => (next ? open(place) : close())}>
      <PopoverTrigger asChild>
        <StatusLineItem
          aria-label={branch ? msg("workspace.branch", { value0: name }) : name}
          aria-keyshortcuts={BRANCHES_KEY.keys}
          title={msg("workspace.branches", { value0: where, value1: BRANCHES_KEY.hint })}
          className="max-w-full shrink"
        >
          <Icon aria-hidden="true" />
          <MiddleCrop text={name} />
          {history ? <Distance ahead={history.sync.ahead} behind={history.sync.behind} /> : null}
        </StatusLineItem>
      </PopoverTrigger>
      <PopoverContent
        side="top"
        align="start"
        collisionPadding={12}
        aria-label={msg("common.branches")}
        className="w-104 max-w-(--radix-popover-content-available-width)"
      >
        <BranchList key={String(moving)} workspace={workspace} history={history} moving={moving} onDone={close} />
      </PopoverContent>
    </Popover>
  );
}
