import { DownloadIcon, EllipsisIcon, ExternalLinkIcon, FolderInputIcon, HistoryIcon, SparklesIcon, Undo2Icon, UploadIcon } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";
import { cn } from "@/lib/utils";
import type { GitHistory } from "../../types";
import { Button } from "../ui/button";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger,
} from "../ui/dropdown-menu";
import { InputGroup, InputGroupAddon, InputGroupButton, InputGroupTextarea } from "../ui/input-group";
import { Kbd } from "../ui/kbd";
import { PulseGrid } from "../ui/pulse-grid";
import { Reveal } from "../ui/reveal";
import { PanelAction } from "./PanelParts";
import { isInWorkspacePanel } from "./claimFocus";
import { COMMIT_KEY, PUSH_KEY } from "./commitKeys";
import { plural } from "./labels";
import type { CommitActions, CommitProblem } from "./useCommitActions";
import type { CommitDraft } from "./useCommitDraft";

const LONG_TITLE = 72;

type DockProps = {
  draft: CommitDraft;
  actions: CommitActions;
  history: GitHistory | undefined;
  /** Files that could be committed, chosen or not. */
  total: number;
  /** The agent is still changing files. */
  paused: boolean;
  onShowCommits: () => void;
  onAskAgent: (text: string) => void;
  onOpenTerminal: () => void;
  /** Puts the commits that no server has on a new branch. */
  onMoveCommits: () => void;
  /** The branch, when nothing else on screen shows it. */
  branch: ReactNode;
};

function MessageField({ draft, disabled }: { draft: CommitDraft; disabled: boolean }) {
  const ref = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    const field = ref.current;
    field?.focus({ preventScroll: true });
    field?.setSelectionRange(field.value.length, field.value.length);
  }, []);
  const [title] = draft.message.split("\n", 1);
  return (
    <InputGroup>
      <InputGroupTextarea
        ref={ref}
        aria-label="Commit message"
        className="max-h-48 min-h-9"
        placeholder="What does this commit do?"
        spellCheck={false}
        disabled={disabled}
        value={draft.message}
        onChange={(event) => draft.type(event.target.value)}
      />
      <InputGroupAddon align="block-end" className="min-h-8">
        {draft.writing ? (
          <span role="status" className="flex items-center gap-2 text-xs font-normal"><PulseGrid />Writing a message</span>
        ) : title.length > LONG_TITLE ? (
          <span className="text-xs font-normal text-(--color-warning)">{title.length} characters in the first line</span>
        ) : draft.writeError ? (
          <span className="truncate text-xs font-normal" title={draft.writeError}>No message could be written</span>
        ) : null}
        {draft.canWrite && !draft.writing ? (
          <InputGroupButton className="ml-auto" size="xs" disabled={disabled} onClick={() => draft.rewrite()}>
            <SparklesIcon aria-hidden="true" />
            {draft.typed ? "Write it for me" : "Write another"}
          </InputGroupButton>
        ) : null}
      </InputGroupAddon>
    </InputGroup>
  );
}

/** What to tell the agent, or null when it cannot help. */
function agentTask(problem: CommitProblem, history: GitHistory | undefined): { label: string; text: string } | null {
  if (problem.retrying || problem.reason === "auth" || problem.reason === "refused") return null;
  if (problem.reason === "conflict") {
    const files = (problem.files ?? []).join(", ");
    if (problem.into) {
      return {
        label: "Let the agent settle it",
        text: `Merge the branch ${problem.into} into ${history?.sync.branch ?? "this branch"} here, in this worktree. Both sides changed ${files}. Keep the intent of both, and tell me what you decided. Do not touch the project folder, and do not push.`,
      };
    }
    return {
      label: "Let the agent settle it",
      text: `Bring the new commits into ${history?.sync.branch ?? "this branch"} the way this repository does it (merge or rebase). Both sides changed ${files}. Keep the intent of both, and tell me what you decided. Do not push.`,
    };
  }
  if (!problem.output) return null;
  return { label: "Ask the agent to fix it", text: `${problem.message} Fix the cause, but do not commit.\n\n${problem.output}` };
}

function WayOut({ problem, actions, onOpenTerminal, onMoveCommits }: { problem: CommitProblem } & Pick<DockProps, "actions" | "onOpenTerminal" | "onMoveCommits">) {
  if (problem.reason === "behind") {
    return <Button type="button" size="xs" onClick={() => void actions.getCommits("server")}>Get new commits</Button>;
  }
  if (problem.reason === "refused") return <Button type="button" size="xs" onClick={onMoveCommits}>Move to a branch</Button>;
  if (problem.reason === "auth") return <Button type="button" size="xs" onClick={onOpenTerminal}>Open the terminal</Button>;
  return null;
}

function Problem({ problem, ...props }: { problem: CommitProblem } & DockProps) {
  const task = agentTask(problem, props.history);
  return (
    <div role="alert" className="flex flex-col gap-1.5 px-2 pt-1.5 text-xs">
      <p className="text-destructive">
        {problem.message}
        {problem.retrying ? " Here is another message." : ""}
      </p>
      {problem.files?.length ? <p className="truncate font-mono text-muted-foreground" title={problem.files.join("\n")}>{problem.files.join(", ")}</p> : null}
      {problem.output ? (
        <pre className="max-h-40 overflow-auto rounded-md bg-muted/50 p-2 font-mono whitespace-pre-wrap text-muted-foreground">{problem.output}</pre>
      ) : null}
      <div className="flex flex-wrap gap-1">
        <WayOut problem={problem} {...props} />
        {task ? <Button type="button" size="xs" variant="secondary" onClick={() => props.onAskAgent(task.text)}>{task.label}</Button> : null}
        <Button type="button" size="xs" variant="ghost" onClick={props.actions.dismissProblem}>Dismiss</Button>
      </div>
    </div>
  );
}

/** Actions that need a server. */
function ServerItems({ history, actions, paused }: Pick<DockProps, "history" | "actions" | "paused">) {
  const sync = history?.sync;
  if (!sync?.remote || !sync.branch) return null;
  const { main } = sync;
  return (
    <>
      <DropdownMenuItem disabled={paused || actions.running} onSelect={() => void actions.getCommits("server")}>
        <DownloadIcon aria-hidden="true" />Get new commits
      </DropdownMenuItem>
      {main !== null && main !== sync.branch ? (
        <DropdownMenuItem disabled={paused || actions.running} onSelect={() => void actions.getCommits("main")}>
          <DownloadIcon aria-hidden="true" />Catch up with {main}
        </DropdownMenuItem>
      ) : null}
      <DropdownMenuItem disabled={!sync.ahead || actions.running} onSelect={() => void actions.push()}>
        <UploadIcon aria-hidden="true" />{sync.ahead ? `Push ${plural(sync.ahead, "commit")}` : "Push"}
      </DropdownMenuItem>
      <DropdownMenuSeparator />
    </>
  );
}

function MoreActions({ draft, actions, history, paused, onShowCommits }: DockProps) {
  const { chosen } = draft;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button type="button" variant="ghost" size="icon-sm" aria-label="More git actions" title="More"><EllipsisIcon /></Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent side="top" align="end" className="w-64">
        <ServerItems history={history} actions={actions} paused={paused} />
        {history?.sync.project_branch ? (
          <DropdownMenuItem disabled={!history.sync.project_missing || paused || actions.running} onSelect={() => void actions.bringIn()}>
            <FolderInputIcon aria-hidden="true" />Add to {history.sync.project_branch} in the project folder
          </DropdownMenuItem>
        ) : null}
        <DropdownMenuItem onSelect={onShowCommits}><HistoryIcon aria-hidden="true" />Show commits</DropdownMenuItem>
        <DropdownMenuItem disabled={!history?.can_take_back || actions.running} onSelect={() => void actions.takeBack()}>
          <Undo2Icon aria-hidden="true" />Take back the last commit
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem
          variant="destructive"
          disabled={!chosen.length || paused || actions.running}
          onSelect={() => void actions.discard(chosen)}
        >
          Discard {plural(chosen.length, "file")}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function summary({ draft, actions, history, total }: DockProps): string {
  if (actions.doing) return actions.doing;
  if (actions.notice) return actions.notice;
  if (history?.pending) return `A ${history.pending} is not finished`;
  const out = total - draft.chosen.length;
  if (total) return out ? `${plural(draft.chosen.length, "file")}, ${out} left out` : plural(total, "file");
  if (!history?.commits.length) return "Nothing to commit yet";
  return history.sync.remote && !history.sync.ahead ? `Everything is on ${history.sync.remote}` : "Everything is committed";
}

type NextStep = { label: string; run: () => void; disabled?: boolean };

/** The one thing to do next: commit, then get what is new, then push. */
function nextStep({ draft, actions, history, total, paused }: DockProps): NextStep | null {
  const files = draft.chosen.length;
  const disabled = actions.running || Boolean(history?.pending);
  const sync = history?.sync;
  if (files && draft.open) return { label: `Commit ${plural(files, "file")}`, disabled, run: () => void (history && actions.commit()) };
  if (files) return { label: "Commit", disabled, run: () => draft.setOpen(true) };
  if (sync?.behind) {
    return { label: `Get ${plural(sync.behind, "new commit")}`, disabled: disabled || paused, run: () => void actions.getCommits("server") };
  }
  if (!sync?.remote && sync?.project_missing) {
    return { label: `Add ${plural(sync.project_missing, "commit")} to ${sync.project_branch}`, disabled: disabled || paused, run: () => void actions.bringIn() };
  }
  if (sync?.remote && sync.ahead) return { label: `Push ${plural(sync.ahead, "commit")}`, disabled, run: () => void actions.push() };
  return total ? { label: "Commit", disabled: true, run: () => undefined } : null;
}

/** Runs the next step from any place in the panel, also while typing the message. */
function useStepKey(press: (all: boolean) => void) {
  const latest = useRef(press);
  useEffect(() => {
    latest.current = press;
  });
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key !== "Enter" || !(event.metaKey || event.ctrlKey) || event.altKey) return;
      if (event.defaultPrevented || event.repeat || !isInWorkspacePanel(event.target)) return;
      event.preventDefault();
      latest.current(event.shiftKey);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
}

function PageLink({ link }: { link: string }) {
  return (
    <Button asChild size="sm" variant="secondary">
      <a href={link} target="_blank" rel="noreferrer"><ExternalLinkIcon aria-hidden="true" />{new URL(link).hostname}</a>
    </Button>
  );
}

/**
 * The next step for the changes above it. The first press opens the message,
 * the second one commits.
 */
export function CommitDock(props: DockProps) {
  const { draft, actions, history, paused, branch } = props;
  const open = draft.open && draft.chosen.length > 0;
  const step = nextStep(props);
  const news = actions.doing ?? actions.notice;
  const canPush = open && Boolean(history?.sync.remote && history.sync.branch);
  useStepKey((all) => {
    if (all && canPush && !step?.disabled) void actions.commit(true);
    else if (step && !step.disabled) step.run();
  });
  return (
    <section data-slot="commit-dock" aria-label="Commit" className="shrink-0 border-t bg-sidebar p-1.5">
      {actions.problem ? <Problem {...props} problem={actions.problem} /> : null}
      <Reveal open={open} from="end"><div className="pb-1.5"><MessageField draft={draft} disabled={actions.running} /></div></Reveal>
      <div className="flex min-h-8 items-center gap-1 pl-2 text-xs">
        <div className="mr-auto flex min-w-0 items-center gap-1">
          {/* A phone has room for one of them: the branch, or what just happened. */}
          {branch ? <div className={cn("min-w-0", news && "hidden @md/panel:block")}>{branch}</div> : null}
          <span role="status" className={cn("min-w-0 truncate text-muted-foreground tabular-nums", branch && !news && "hidden @md/panel:inline")}>
            {summary(props)}
          </span>
        </div>
        {actions.undoable && !open ? (
          <PanelAction
            icon={Undo2Icon}
            label="Undo"
            hint={actions.undoable.title ? `Undo: ${actions.undoable.title}` : "Undo the last action"}
            shortcut="Z"
            disabled={actions.running}
            onClick={() => void actions.undo()}
          >
            <span className="hidden @md/panel:inline">Undo</span>
          </PanelAction>
        ) : null}
        {actions.page && !step ? <PageLink link={actions.page} /> : null}
        {canPush ? (
          <Button type="button" size="sm" variant="ghost" className="hidden @md/panel:inline-flex" disabled={step?.disabled} aria-keyshortcuts={PUSH_KEY.keys} title={PUSH_KEY.hint} onClick={() => void actions.commit(true)}>
            Commit and push
          </Button>
        ) : null}
        {step ? (
          <Button
            type="button"
            size="sm"
            disabled={step.disabled}
            aria-label={step.label}
            aria-keyshortcuts={COMMIT_KEY.keys}
            title={paused ? "The agent is still working" : undefined}
            onClick={step.run}
          >
            {actions.running ? <PulseGrid /> : null}
            {step.label}
            <Kbd>{COMMIT_KEY.hint}</Kbd>
          </Button>
        ) : null}
        <MoreActions {...props} />
      </div>
    </section>
  );
}
