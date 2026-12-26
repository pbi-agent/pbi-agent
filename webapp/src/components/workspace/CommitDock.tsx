import { EllipsisIcon, HistoryIcon, SparklesIcon, Undo2Icon } from "lucide-react";
import { useEffect, useRef } from "react";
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
import { COMMIT_KEY } from "./commitKeys";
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

function Problem({ problem, onAskAgent, onDismiss }: {
  problem: CommitProblem;
  onAskAgent: (text: string) => void;
  onDismiss: () => void;
}) {
  return (
    <div role="alert" className="flex flex-col gap-1.5 px-2 pt-1.5 text-xs">
      <p className="text-destructive">
        {problem.message}
        {problem.retrying ? " Here is another message." : ""}
      </p>
      {problem.output ? (
        <pre className="max-h-40 overflow-auto rounded-md bg-muted/50 p-2 font-mono whitespace-pre-wrap text-muted-foreground">{problem.output}</pre>
      ) : null}
      <div className="flex gap-1">
        {problem.output && !problem.retrying ? (
          <Button type="button" size="xs" variant="secondary" onClick={() => onAskAgent(`${problem.message} Fix the cause, but do not commit.\n\n${problem.output}`)}>
            Ask the agent to fix it
          </Button>
        ) : null}
        <Button type="button" size="xs" variant="ghost" onClick={onDismiss}>Dismiss</Button>
      </div>
    </div>
  );
}

function MoreActions({ draft, actions, history, paused, onShowCommits }: Omit<DockProps, "total" | "onAskAgent">) {
  const { chosen } = draft;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button type="button" variant="ghost" size="icon-sm" aria-label="More git actions" title="More"><EllipsisIcon /></Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent side="top" align="end" className="w-64">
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
  if (actions.notice) return actions.notice;
  if (history?.pending) return `A ${history.pending} is not finished`;
  if (!total) return history?.commits.length ? "Everything is committed" : "Nothing to commit yet";
  const out = total - draft.chosen.length;
  return out ? `${plural(draft.chosen.length, "file")}, ${out} left out` : plural(total, "file");
}

/** Commits from any place in the panel, also while typing the message. */
function useCommitKey(press: () => void) {
  const latest = useRef(press);
  useEffect(() => {
    latest.current = press;
  });
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key !== "Enter" || !(event.metaKey || event.ctrlKey) || event.shiftKey || event.altKey) return;
      if (event.defaultPrevented || event.repeat || !isInWorkspacePanel(event.target)) return;
      event.preventDefault();
      latest.current();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
}

/**
 * The next step for the changes above it. The first press opens the message,
 * the second one commits.
 */
export function CommitDock(props: DockProps) {
  const { draft, actions, history, total, paused, onAskAgent } = props;
  // The message can be opened before the history is there.
  const blocked = !draft.chosen.length || Boolean(history?.pending);
  const open = draft.open && total > 0;
  const press = () => {
    if (blocked || actions.running) return;
    if (open) void (history && actions.commit());
    else draft.setOpen(true);
  };
  useCommitKey(press);
  const label = open ? `Commit ${plural(draft.chosen.length, "file")}` : "Commit";
  return (
    <section data-slot="commit-dock" aria-label="Commit" className="shrink-0 border-t bg-sidebar p-1.5">
      {actions.problem ? <Problem problem={actions.problem} onAskAgent={onAskAgent} onDismiss={actions.dismissProblem} /> : null}
      <Reveal open={open} from="end"><div className="pb-1.5"><MessageField draft={draft} disabled={actions.running} /></div></Reveal>
      <div className="flex h-8 items-center gap-1 pl-2 text-xs">
        <span role="status" className="mr-auto truncate text-muted-foreground tabular-nums">{summary(props)}</span>
        {actions.undoable ? (
          <PanelAction
            icon={Undo2Icon}
            label="Undo"
            hint={actions.undoable.title ? `Undo: ${actions.undoable.title}` : "Undo the last action"}
            shortcut="Z"
            disabled={actions.running}
            onClick={() => void actions.undo()}
          >
            Undo
          </PanelAction>
        ) : null}
        {total ? (
          <Button
            type="button"
            size="sm"
            disabled={blocked || actions.running}
            aria-label={label}
            aria-keyshortcuts={COMMIT_KEY.keys}
            title={paused ? "The agent is still working" : undefined}
            onClick={press}
          >
            {actions.running ? <PulseGrid /> : null}
            {label}
            <Kbd>{COMMIT_KEY.hint}</Kbd>
          </Button>
        ) : null}
        <MoreActions {...props} />
      </div>
    </section>
  );
}
