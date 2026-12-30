import { useTranslation } from "react-i18next";
import { countLabel } from "@/i18n/format";
import { msg } from "@/i18n";
import { DownloadIcon, EllipsisIcon, ExternalLinkIcon, FolderInputIcon, GitBranchIcon, GitPullRequestIcon, HistoryIcon, SparklesIcon, SquareSlashIcon, Undo2Icon, UploadIcon } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";
import { cn } from "@/lib/utils";
import type { GitHistory } from "../../types";
import { useTerminalStore } from "../terminal/terminalStore";
import { Button } from "../ui/button";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger,
} from "../ui/dropdown-menu";
import { InputGroup, InputGroupAddon, InputGroupButton, InputGroupInput, InputGroupTextarea } from "../ui/input-group";
import { Kbd } from "../ui/kbd";
import { PulseGrid } from "../ui/pulse-grid";
import { Reveal } from "../ui/reveal";
import { PanelAction } from "./PanelParts";
import { RequestDock } from "./RequestDock";
import { isInWorkspacePanel } from "./claimFocus";
import { COMMIT_KEY, PUSH_KEY } from "./commitKeys";
import { commandLabel, nextStep, requestTask, type NextStep, type StepSource } from "./nextStep";
import type { CommitProblem, ResultPage } from "./useCommitActions";
import type { CommitDraft } from "./useCommitDraft";

const LONG_TITLE = 72;

type DockProps = StepSource & {
  onShowCommits: () => void;
  onOpenTerminal: () => void;
  /** The branch, when nothing else on screen shows it. */
  branch: ReactNode;
};

/** The first commit of work that is on no branch yet names the branch. */
function BranchField({ draft, disabled }: { draft: CommitDraft; disabled: boolean }) {
  const { t: msg } = useTranslation("ui");
  return (
    <InputGroup>
      <InputGroupAddon><GitBranchIcon aria-hidden="true" /></InputGroupAddon>
      <InputGroupInput
        aria-label={msg("workspace.newBranch")}
        placeholder={msg("workspace.stayWithoutABranch")}
        autoComplete="off"
        spellCheck={false}
        disabled={disabled}
        value={draft.typedBranch ?? draft.branch}
        onChange={(event) => draft.typeBranch(event.target.value)}
      />
      {draft.branch ? <InputGroupAddon align="inline-end"><span className="text-xs font-normal">{msg("workspace.newBranchInline")}</span></InputGroupAddon> : null}
    </InputGroup>
  );
}

function MessageField({ draft, disabled, feedback }: { draft: CommitDraft; disabled: boolean; feedback?: string }) {
  const { t: msg } = useTranslation("ui");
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
        aria-label={msg("workspace.commitMessage")}
        className="max-h-48 min-h-9"
        placeholder={msg("workspace.whatDoesThisCommitDo")}
        spellCheck={false}
        disabled={disabled}
        value={draft.message}
        onChange={(event) => draft.type(event.target.value)}
      />
      <InputGroupAddon align="block-end" className="min-h-8">
        {draft.writing ? (
          <span role="status" className="flex items-center gap-2 text-xs font-normal"><PulseGrid />{msg("workspace.writingAMessage")}</span>
        ) : title.length > LONG_TITLE ? (
          <span className="text-xs font-normal text-(--color-warning)">{title.length} {msg("workspace.charactersInTheFirstLine")}</span>
        ) : draft.writeError ? (
          <span className="truncate text-xs font-normal" title={draft.writeError}>{msg("workspace.noMessageCouldBeWritten")}</span>
        ) : null}
        {draft.canWrite && !draft.writing ? (
          <InputGroupButton className="ml-auto" size="xs" disabled={disabled} onClick={() => draft.rewrite(feedback)}>
            <SparklesIcon aria-hidden="true" />
            {draft.generated ? msg("workspace.writeAnother") : msg("workspace.writeItForMe")}
          </InputGroupButton>
        ) : null}
      </InputGroupAddon>
    </InputGroup>
  );
}

/** What to tell the agent, or null when it cannot help. */
function agentTask(problem: CommitProblem, history: GitHistory | undefined): { label: string; text: string } | null {
  if (problem.reason === "auth" || problem.reason === "refused") return null;
  if (problem.reason === "conflict") {
    const files = (problem.files ?? []).join(", ");
    if (problem.into) {
      return {
        label: msg("workspace.letTheAgentSettleIt"),
        text: `Merge the branch ${problem.into} into ${history?.sync.branch ?? "this branch"} here, in this worktree. Both sides changed ${files}. Keep the intent of both, and tell me what you decided. Do not touch the project folder, and do not push.`,
      };
    }
    return {
      label: msg("workspace.letTheAgentSettleIt"),
      text: `Bring the new commits into ${history?.sync.branch ?? "this branch"} the way this repository does it (merge or rebase). Both sides changed ${files}. Keep the intent of both, and tell me what you decided. Do not push.`,
    };
  }
  if (!problem.output) return null;
  return { label: msg("workspace.askTheAgentToFixIt"), text: `${problem.message} Fix the cause, but do not commit.\n\n${problem.output}` };
}

function WayOut({ problem, actions, onOpenTerminal, onMoveCommits }: { problem: CommitProblem } & Pick<DockProps, "actions" | "onOpenTerminal" | "onMoveCommits">) {
  const { t: msg } = useTranslation("ui");
  if (problem.reason === "behind") {
    return <Button type="button" size="xs" onClick={() => void actions.getCommits("server")}>{msg("workspace.getNewCommits")}</Button>;
  }
  if (problem.reason === "refused") return <Button type="button" size="xs" onClick={onMoveCommits}>{msg("workspace.moveToABranch")}</Button>;
  if (problem.reason === "auth") return <Button type="button" size="xs" onClick={onOpenTerminal}>{msg("workspace.openTheTerminal")}</Button>;
  return null;
}

function Problem({ problem, ...props }: { problem: CommitProblem } & DockProps) {
  const { t: msg } = useTranslation("ui");
  const task = agentTask(problem, props.history);
  return (
    <div role="alert" className="flex flex-col gap-1.5 px-2 pt-1.5 text-xs">
      <p className="text-destructive">
        {problem.message}
      </p>
      {problem.files?.length ? <p className="truncate font-mono text-muted-foreground" title={problem.files.join("\n")}>{problem.files.join(", ")}</p> : null}
      {problem.output ? (
        <pre className="max-h-40 overflow-auto rounded-md bg-muted/50 p-2 font-mono whitespace-pre-wrap text-muted-foreground">{problem.output}</pre>
      ) : null}
      <div className="flex flex-wrap gap-1">
        <WayOut problem={problem} {...props} />
        {task ? <Button type="button" size="xs" variant="secondary" onClick={() => props.onAskAgent(task.text)}>{task.label}</Button> : null}
        <Button type="button" size="xs" variant="ghost" onClick={props.actions.dismissProblem}>{msg("workspace.dismiss")}</Button>
      </div>
    </div>
  );
}

/** Pull requests, or what is missing to have them. */
function RequestItems({ request, actions, onOpenTerminal }: Pick<DockProps, "request" | "actions" | "onOpenTerminal">) {
  const { t: msg } = useTranslation("ui");
  const runCommand = useTerminalStore((state) => state.runCommand);
  if (request.canOpen) {
    return (
      <DropdownMenuItem disabled={actions.running} onSelect={() => request.form.setOpen(true)}>
        <GitPullRequestIcon aria-hidden="true" />{msg("workspace.createPR")}
      </DropdownMenuItem>
    );
  }
  if (request.missing === "sign_in") {
    return (
      <DropdownMenuItem
        onSelect={() => {
          onOpenTerminal();
          runCommand("gh auth login");
        }}
      >
        <GitPullRequestIcon aria-hidden="true" />{msg("workspace.signInForPullRequests")}
      </DropdownMenuItem>
    );
  }
  if (request.missing !== "tool") return null;
  return (
    <DropdownMenuItem asChild>
      <a href="https://cli.github.com" target="_blank" rel="noreferrer">
        <GitPullRequestIcon aria-hidden="true" />{msg("workspace.installGhForPullRequests")}
      </a>
    </DropdownMenuItem>
  );
}

/** Commands that the project adds to these actions. */
function ProjectItems({ history, onAskAgent }: Pick<DockProps, "history" | "onAskAgent">) {
  const commands = history?.commands?.filter((command) => command.step === "menu") ?? [];
  if (!commands.length) return null;
  return (
    <>
      {commands.map((command) => (
        <DropdownMenuItem key={command.alias} title={command.description} onSelect={() => onAskAgent(command.alias)}>
          <SquareSlashIcon aria-hidden="true" />{commandLabel(command)}
        </DropdownMenuItem>
      ))}
      <DropdownMenuSeparator />
    </>
  );
}

/** Actions that need a server. */
function ServerItems({ history, actions, request, paused, onOpenTerminal }: DockProps) {
  const { t: msg } = useTranslation("ui");
  const sync = history?.sync;
  if (!sync?.remote || !sync.branch) return null;
  const { main } = sync;
  return (
    <>
      <DropdownMenuItem disabled={paused || actions.running} onSelect={() => void actions.getCommits("server")}>
        <DownloadIcon aria-hidden="true" />{msg("workspace.getNewCommits")}
      </DropdownMenuItem>
      {main !== null && main !== sync.branch ? (
        <DropdownMenuItem disabled={paused || actions.running} onSelect={() => void actions.getCommits("main")}>
          <DownloadIcon aria-hidden="true" />{msg("workspace.catchUpWith")} {main}
        </DropdownMenuItem>
      ) : null}
      <DropdownMenuItem disabled={!sync.ahead || actions.running} onSelect={() => void actions.push()}>
        <UploadIcon aria-hidden="true" />{sync.ahead ? msg("workspace.push", { value0: countLabel(sync.ahead, "commit") }) : msg("workspace.pushAction")}
      </DropdownMenuItem>
      <RequestItems request={request} actions={actions} onOpenTerminal={onOpenTerminal} />
      {sync.page ? (
        <DropdownMenuItem asChild>
          <a href={sync.page} target="_blank" rel="noreferrer">
            <ExternalLinkIcon aria-hidden="true" /><span className="truncate">{msg("workspace.seeTheBranchOn")} {new URL(sync.page).hostname}</span>
          </a>
        </DropdownMenuItem>
      ) : null}
      <DropdownMenuSeparator />
    </>
  );
}

function MoreActions(props: DockProps) {
  const { t: msg } = useTranslation("ui");
  const { draft, actions, history, paused, onShowCommits } = props;
  const { chosen } = draft;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button type="button" variant="ghost" size="icon-sm" aria-label={msg("workspace.moreGitActions")} title={msg("workspace.more")}><EllipsisIcon /></Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent side="top" align="end" className="w-64">
        <ProjectItems {...props} />
        <ServerItems {...props} />
        {history?.sync.project_branch ? (
          <DropdownMenuItem disabled={!history.sync.project_missing || paused || actions.running} onSelect={() => void actions.bringIn()}>
            <FolderInputIcon aria-hidden="true" />{msg("workspace.addTo")} {history.sync.project_branch} {msg("workspace.inTheProjectFolder")}
          </DropdownMenuItem>
        ) : null}
        <DropdownMenuItem onSelect={onShowCommits}><HistoryIcon aria-hidden="true" />{msg("workspace.showCommits")}</DropdownMenuItem>
        <DropdownMenuItem disabled={!history?.can_take_back || actions.running} onSelect={() => void actions.takeBack()}>
          <Undo2Icon aria-hidden="true" />{msg("workspace.takeBackTheLastCommit")}
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem
          variant="destructive"
          disabled={!chosen.length || paused || actions.running}
          onSelect={() => void actions.discard(chosen)}
        >
          {msg("workspace.discard")} {countLabel(chosen.length, "file")}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function summary({ draft, actions, history, total }: DockProps): string {
  if (actions.doing) return actions.doing;
  if (actions.notice) return actions.notice;
  if (history?.pending) return msg("workspace.aIsNotFinished", { value0: history.pending });
  const out = total - draft.chosen.length;
  const loose = history?.sync.loose;
  if (total) return out ? msg("workspace.excludedSummary", { value0: countLabel(draft.chosen.length, "file"), value1: out }) : countLabel(total, "file");
  if (loose) return msg("workspace.onNoBranchYet", { value0: countLabel(loose, "commit") });
  if (!history?.commits.length) return msg("workspace.nothingToCommitYet");
  return history.sync.remote && history.sync.branch && !history.sync.ahead ? msg("workspace.everythingIsOn", { value0: history.sync.remote }) : msg("workspace.everythingIsCommitted");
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

function resultLabel(result: ResultPage) {
  if (result.kind === "request") return msg("workspace.viewPullRequest");
  if (!result.count) return msg("workspace.viewBranch");
  return result.count === 1 ? msg("workspace.viewCommit") : msg("workspace.view", { value0: countLabel(result.count, "commit") });
}

type PageProps = Pick<DockProps, "actions" | "request">;

/** Prefer the live PR over a push result or an offer to create one elsewhere. */
function pageTarget({ actions: { page }, request }: PageProps) {
  if (request.request) return { link: request.request.link, label: msg("workspace.viewPullRequest"), persistent: true };
  if (!page) return null;
  if (page.offer && !request.canOpen) {
    return { link: page.offer, label: msg("workspace.goOnAt", { value0: new URL(page.offer).hostname }), persistent: false };
  }
  const { result } = page;
  return result && { link: result.link, label: resultLabel(result), persistent: result.kind === "request" };
}

function PageLink(props: PageProps) {
  const target = pageTarget(props);
  if (!target) return null;
  return (
    <Button asChild size="sm" variant="ghost">
      <a href={target.link} target="_blank" rel="noreferrer" aria-label={target.label} title={target.label}>
        <ExternalLinkIcon aria-hidden="true" />
        <span className={target.persistent ? undefined : "hidden @md/panel:inline"}>{target.label}</span>
      </a>
    </Button>
  );
}

function UndoAction({ actions }: Pick<DockProps, "actions">) {
  const { t: msg } = useTranslation("ui");
  const { undoable, running, undo } = actions;
  if (!undoable) return null;
  return (
    <PanelAction
      icon={Undo2Icon}
      label={msg("workspace.undo")}
      hint={undoable.title ? msg("workspace.undoDescription", { value0: undoable.title }) : msg("workspace.undoTheLastAction")}
      shortcut="Z"
      disabled={running}
      onClick={() => void undo()}
    >
      <span className="hidden @md/panel:inline">{msg("workspace.undo")}</span>
    </PanelAction>
  );
}

function StepButton({ step, running, paused }: { step: NextStep; running: boolean; paused: boolean }) {
  const { t: msg } = useTranslation("ui");
  return (
    <Button
      type="button"
      size="sm"
      disabled={step.disabled}
      aria-label={step.label}
      aria-keyshortcuts={COMMIT_KEY.keys}
      title={paused ? msg("workspace.theAgentIsStillWorking") : undefined}
      onClick={step.run}
    >
      {running ? <PulseGrid /> : null}
      {step.label}
      <Kbd>{COMMIT_KEY.hint}</Kbd>
    </Button>
  );
}

/** What stands next to the next step: undo, where to see the result, or the way back. */
function SideActions({ actions, request, writing }: Pick<DockProps, "actions" | "request"> & { writing: boolean }) {
  const { t: msg } = useTranslation("ui");
  const { form, merging } = request;
  if (form.open || merging.asking) {
    return <Button type="button" size="sm" variant="ghost" onClick={() => (form.open ? form.setOpen(false) : merging.setAsking(false))}>{msg("common.cancel")}</Button>;
  }
  if (writing) return null;
  return (
    <>
      <PageLink actions={actions} request={request} />
      <UndoAction actions={actions} />
    </>
  );
}

/**
 * The next step for the changes above it. The first press opens the message,
 * the second one commits.
 */
export function CommitDock(props: DockProps) {
  const { t: msg } = useTranslation("ui");
  const { draft, actions, history, paused, request, branch } = props;
  const open = draft.open && draft.chosen.length > 0 && !request.form.open;
  const step = nextStep(props);
  const pull = request.request;
  const task = pull && !paused ? requestTask(pull, step) : null;
  const news = actions.doing ?? actions.notice;
  const canPush = open && Boolean(history?.sync.remote && (history.sync.branch || draft.branch));
  useStepKey((all) => {
    if (all && canPush && !step?.disabled) void actions.commit(true);
    else if (step && !step.disabled) step.run();
  });
  return (
    <section data-slot="commit-dock" aria-label={msg("workspace.commit")} className="shrink-0 border-t bg-sidebar p-1.5">
      {actions.problem ? <Problem {...props} problem={actions.problem} /> : null}
      <RequestDock
        work={request}
        running={actions.running}
        fix={pull && task ? { label: task.label, run: () => props.onAskAgent(task.text(pull)) } : null}
      />
      <Reveal open={open} from="end"><div className="flex flex-col gap-1.5 pb-1.5">{draft.needsBranch ? <BranchField draft={draft} disabled={actions.running} /> : null}<MessageField feedback={actions.problem?.feedback} draft={draft} disabled={actions.running} /></div></Reveal>
      <div className="flex min-h-8 items-center gap-1 pl-2 text-xs">
        <div className="mr-auto flex min-w-0 items-center gap-1">
          {/* A phone has room for one of them: the branch, or what just happened. */}
          {branch ? <div className={cn("min-w-0", news && "hidden @md/panel:block")}>{branch}</div> : null}
          <span role="status" className={cn("min-w-0 truncate text-muted-foreground tabular-nums", branch && !news && "hidden @md/panel:inline")}>
            {summary(props)}
          </span>
        </div>
        <SideActions actions={actions} request={request} writing={open} />
        {canPush ? (
          <Button type="button" size="sm" variant="ghost" className="hidden @md/panel:inline-flex" disabled={step?.disabled} aria-keyshortcuts={PUSH_KEY.keys} title={PUSH_KEY.hint} onClick={() => void actions.commit(true)}>
            {msg("workspace.commitAndPush")}
          </Button>
        ) : null}
        {step ? <StepButton step={step} running={actions.running} paused={paused} /> : null}
        <MoreActions {...props} />
      </div>
    </section>
  );
}
