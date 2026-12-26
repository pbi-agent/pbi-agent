import { useQuery } from "@tanstack/react-query";
import { CheckIcon, CloudIcon, GitBranchIcon, GitCommitHorizontalIcon, PlusIcon, SearchIcon } from "lucide-react";
import { useId, useState, type KeyboardEvent } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { cn } from "@/lib/utils";
import { timeAgo } from "@/lib/timeAgo";
import { createBranch, deleteMergedBranches, fetchGitBranches, moveToBranch, switchBranch } from "../../api";
import type { GitActionResult, GitBranch, GitError, GitHistory } from "../../types";
import type { useSessionWorkspace } from "../session/useSessionWorkspace";
import { Button } from "../ui/button";
import { InputGroup, InputGroupAddon, InputGroupInput } from "../ui/input-group";
import { Popover, PopoverContent, PopoverTrigger } from "../ui/popover";
import { StatusLineItem } from "../ui/status-line";
import { branchChoices, branchName, nameFromTitle, type BranchChoice } from "./branchChoices";
import { BRANCHES_KEY, useBranchSwitcher, type SwitcherPlace } from "./switcherPlace";
import { splitPath } from "./fileTree";
import { plural } from "./labels";
import { BRANCHES, useGitWork } from "./useGitWork";

type Workspace = Pick<ReturnType<typeof useSessionWorkspace>, "workspaceQueryKey" | "tree">;

const ROW = "flex w-full min-w-0 cursor-pointer items-center gap-2.5 rounded-md px-2 py-1.5 text-left data-picked:bg-hover [&_svg]:size-3.5 [&_svg]:shrink-0";

/** Commits on their way in either direction. */
function Distance({ ahead, behind }: { ahead: number; behind: number }) {
  if (!ahead && !behind) return null;
  return (
    <span className="flex shrink-0 gap-1 text-muted-foreground tabular-nums">
      {ahead ? <span title={`${plural(ahead, "commit")} only here`}>{"\u2191"}{ahead}</span> : null}
      {behind ? <span title={plural(behind, "new commit")}>{"\u2193"}{behind}</span> : null}
    </span>
  );
}

function BranchText({ branch }: { branch: GitBranch }) {
  const detail = branch.session_id ? "Open in another session" : branch.in_project ? "Open in the project folder" : branch.folder ? `Open in ${branch.folder}` : `${branch.title}, ${timeAgo(branch.date)}`;
  return (
    <>
      <span className="min-w-0 flex-1">
        <span className="block truncate font-medium">{branch.name}</span>
        <span className="block truncate text-xs text-muted-foreground" title={detail}>{detail}</span>
      </span>
      <span className="flex shrink-0 items-center gap-2 text-xs">
        {branch.waiting ? <span className="text-(--color-warning)">files waiting</span> : null}
        {branch.remote ? <span className="text-muted-foreground">{branch.remote}</span> : null}
        <Distance ahead={branch.ahead} behind={branch.behind} />
      </span>
    </>
  );
}

function ChoiceRow({ choice, id, picked, onPoint, onChoose }: {
  choice: BranchChoice;
  id: string;
  picked: boolean;
  onPoint: () => void;
  onChoose: () => void;
}) {
  const Icon = choice.kind !== "go" ? PlusIcon : choice.branch.current ? CheckIcon : choice.branch.remote ? CloudIcon : GitBranchIcon;
  return (
    <li
      id={id}
      role="option"
      aria-selected={picked}
      data-picked={picked || undefined}
      className={cn(ROW, choice.kind === "go" && choice.branch.folder && !choice.branch.session_id && "opacity-60")}
      ref={picked ? (row) => row?.scrollIntoView?.({ block: "nearest" }) : undefined}
      onPointerMove={onPoint}
      onClick={onChoose}
    >
      <Icon aria-hidden="true" className={cn(choice.kind === "go" && !choice.branch.current && "text-muted-foreground")} />
      {choice.kind === "go" ? <BranchText branch={choice.branch} /> : (
        <span className="min-w-0 flex-1">
          <span className="block truncate font-medium">Create {choice.name}</span>
          <span className="block truncate text-xs text-muted-foreground">
            {choice.kind === "move" ? "Takes your commits with it" : `From ${choice.from}`}
          </span>
        </span>
      )}
    </li>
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
  const what = files.length === 1 ? splitPath(files[0]).name : plural(files.length, "changed file");
  return (
    <div className="flex flex-col gap-2 p-1">
      <div>
        <p className="font-medium">{what} {files.length === 1 ? "is" : "are"} different on {target}</p>
        <p className="text-xs text-muted-foreground">Your changes cannot come along.</p>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button type="button" size="sm" autoFocus disabled={disabled} onClick={onLeave}>Leave my files here</Button>
        <Button type="button" size="sm" variant="ghost" disabled={disabled} onClick={onStay}>Stay</Button>
      </div>
      <p className="text-xs text-muted-foreground">All your changed files then wait on {branch ?? "this branch"} until you come back.</p>
    </div>
  );
}

/** Title of the latest commit that says what the work is about. */
function ownTitle(history: GitHistory | undefined): string {
  return history?.commits.find((commit) => commit.local && !commit.title.startsWith("Merge "))?.title ?? "";
}

type Question = { files: string[]; target: string; leave: () => Promise<GitActionResult> };

function BranchList({ workspace, history, moving, onDone }: {
  workspace: Workspace;
  history: GitHistory | undefined;
  moving: boolean;
  onDone: () => void;
}) {
  const id = useId();
  const { workspaceQueryKey, tree } = workspace;
  const current = tree?.git_branch ?? null;
  const { run, running } = useGitWork(workspace, false);
  const navigate = useNavigate();
  const [query, setQuery] = useState(() => (moving ? nameFromTitle(ownTitle(history)) : ""));
  const [picked, setPicked] = useState(0);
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

  function choose(choice: BranchChoice | undefined) {
    if (!choice) return;
    if (choice.kind === "move") {
      void act(() => moveToBranch(workspaceQueryKey, choice.name));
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

  function onKeyDown(event: KeyboardEvent) {
    const step = event.key === "ArrowDown" ? 1 : event.key === "ArrowUp" ? -1 : 0;
    if (step && choices.length) setPicked((picked + step + choices.length) % choices.length);
    else if (event.key === "Enter" && !event.nativeEvent.isComposing) choose(choices[picked]);
    else return;
    event.preventDefault();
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
      <InputGroup>
        <InputGroupAddon><SearchIcon aria-hidden="true" /></InputGroupAddon>
        <InputGroupInput
          autoFocus
          role="combobox"
          aria-label={moving ? "Name of the new branch" : "Find or create a branch"}
          aria-expanded="true"
          aria-controls={`${id}-list`}
          aria-activedescendant={choices.length ? `${id}-${picked}` : undefined}
          placeholder={moving ? "Name of the new branch" : "Find or create a branch"}
          autoComplete="off"
          spellCheck={false}
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setPicked(0);
          }}
          onKeyDown={onKeyDown}
        />
      </InputGroup>
      <ul id={`${id}-list`} role="listbox" aria-label="Branches" aria-busy={running} className={cn("-mx-1 max-h-80 overflow-y-auto", running && "opacity-60")}>
        {choices.map((choice, index) => (
          <ChoiceRow
            key={choice.key}
            id={`${id}-${index}`}
            choice={choice}
            picked={index === picked}
            onPoint={() => setPicked(index)}
            onChoose={() => choose(choice)}
          />
        ))}
      </ul>
      {error || loadError ? (
        <div role="alert" className="text-xs">
          <p className="text-destructive">{error?.message ?? loadError?.message}</p>
          {error?.output ? <pre className="mt-1 max-h-32 overflow-auto font-mono whitespace-pre-wrap text-muted-foreground">{error.output}</pre> : null}
        </div>
      ) : null}
      {merged && !query && !moving ? (
        <div className="-mx-2.5 flex items-center justify-between gap-2 border-t px-2.5 pt-2 text-xs text-muted-foreground">
          <span>{merged === 1 ? "1 branch is" : `${merged} branches are`} already in {listed.main}</span>
          <Button type="button" size="xs" variant="ghost" disabled={running} onClick={() => void act(() => deleteMergedBranches(workspaceQueryKey))}>Delete</Button>
        </div>
      ) : null}
    </>
  );
}

/** Name of the branch. It opens the way to all others. */
export function BranchSwitcher({ workspace, place }: { workspace: Workspace; place: SwitcherPlace }) {
  const { tree } = workspace;
  const { place: openPlace, moving, open, close } = useBranchSwitcher();
  const { history } = useGitWork(workspace, false);
  const branch = tree?.git_branch;
  if (!tree?.git_repository) return null;
  const name = branch ?? (tree.git_detached_head ? `Detached at ${tree.git_detached_head.slice(0, 7)}` : null);
  if (name === null) return null;
  const Icon = branch ? GitBranchIcon : GitCommitHorizontalIcon;
  return (
    <Popover open={openPlace === place} onOpenChange={(next) => (next ? open(place) : close())}>
      <PopoverTrigger asChild>
        <StatusLineItem
          aria-label={branch ? `Branch ${name}` : name}
          aria-keyshortcuts={BRANCHES_KEY.keys}
          title={`${name}\nBranches (${BRANCHES_KEY.hint})`}
          className="max-w-full shrink"
        >
          <Icon aria-hidden="true" />
          <span className="min-w-6 truncate">{name}</span>
          {history ? <Distance ahead={history.sync.ahead} behind={history.sync.behind} /> : null}
        </StatusLineItem>
      </PopoverTrigger>
      <PopoverContent
        side="top"
        align="start"
        collisionPadding={12}
        aria-label="Branches"
        className="w-104 max-w-(--radix-popover-content-available-width)"
      >
        <BranchList key={String(moving)} workspace={workspace} history={history} moving={moving} onDone={close} />
      </PopoverContent>
    </Popover>
  );
}
