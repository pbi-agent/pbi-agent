import type { GitHistory, GitRequest } from "../../types";
import { plural } from "./labels";
import type { CommitActions } from "./useCommitActions";
import type { CommitDraft } from "./useCommitDraft";
import type { RequestWork } from "./useRequest";

export type NextStep = { label: string; run: () => void; disabled?: boolean };

export type StepSource = {
  draft: CommitDraft;
  actions: CommitActions;
  request: RequestWork;
  history: GitHistory | undefined;
  /** Files that could be committed, chosen or not. */
  total: number;
  /** The agent is still changing files. */
  paused: boolean;
  onAskAgent: (text: string) => void;
  /** Puts the commits that no server has on a new branch. */
  onMoveCommits: () => void;
};

type Command = NonNullable<GitHistory["commands"]>[number];

/** A name such as `send-to-review`, as a label. */
export function commandLabel({ name }: Command): string {
  const words = name.replace(/[-_]+/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** The project can put a command of its own in the place of a step. */
function ownStep({ history, onAskAgent }: StepSource, step: Command["step"]): NextStep | null {
  const command = history?.commands?.find((item) => item.step === step);
  return command ? { label: commandLabel(command), run: () => onAskAgent(command.alias) } : null;
}

function commitStep(source: StepSource): NextStep {
  const { draft, actions, history } = source;
  if (!draft.open) return ownStep(source, "commit") ?? { label: "Commit", run: () => draft.setOpen(true) };
  return { label: `Commit ${plural(draft.chosen.length, "file")}`, run: () => void (history && actions.commit()) };
}

/** Work on a pull request that the agent can do. */
type RequestTask = { label: string; text: (request: GitRequest) => string };

const FIX_CHECKS: RequestTask = {
  label: "Let the agent fix the checks",
  text: ({ number, checks }) => {
    const failed = checks.filter((check) => check.state === "failed").map(({ name, link }) => (link ? `${name} (${link})` : name));
    return `These checks of pull request #${number} failed: ${failed.join(", ")}. Read what they report with gh, find the cause and fix it here. If a report is a false alarm, tell me why instead of changing code. Do not commit.`;
  },
};

const REQUEST_TASKS: Partial<Record<NonNullable<GitRequest["blocker"]>, RequestTask>> = {
  conflict: {
    label: "Let the agent fix the conflicts",
    text: ({ number, base }) => `Pull request #${number} has conflicts with ${base}. Fetch the latest ${base} and bring it into this branch the way this repository does it (merge or rebase). Keep the intent of both sides, and build generated files anew instead of merging them by hand. Do not lose uncommitted changes: if they are in the way, stop and tell me. Commit only what this needs, tell me what you decided, and do not push.`,
  },
  checks_failed: FIX_CHECKS,
  changes_requested: {
    label: "Let the agent handle the review",
    text: ({ number }) => `Read the review of pull request #${number} with gh, including the comments on lines. Treat them as suggestions: make the changes that are right, and tell me which ones you left out and why. Do not commit, and do not answer on GitHub.`,
  },
};

/** What the agent can do about a pull request besides the next step, the most urgent first. */
export function requestTask(request: GitRequest, next: NextStep | null): RequestTask | null {
  if (request.state === "merged") return null;
  const tasks = [
    request.blocker ? REQUEST_TASKS[request.blocker] : undefined,
    // Failed checks do not always stand in the way of a merge.
    request.checks.some((check) => check.state === "failed") ? FIX_CHECKS : undefined,
  ];
  return tasks.find((task) => task && task.label !== next?.label) ?? null;
}

function requestStep(source: StepSource, request: GitRequest): NextStep | null {
  const { request: work, actions, history, paused, onAskAgent } = source;
  if (request.state === "merged") {
    // In a worktree, the main branch is open somewhere else.
    return history?.sync.project_branch || !history?.sync.main ? null : { label: `Go to ${history.sync.main}`, disabled: paused, run: () => void work.leave() };
  }
  const { blocker } = request;
  if (blocker === "draft") return { label: "Ask for a review", run: () => void work.ready() };
  if (blocker === "behind") {
    return { label: `Catch up with ${request.base}`, disabled: paused, run: () => void actions.getCommits("main") };
  }
  if (blocker) {
    const task = REQUEST_TASKS[blocker];
    return task ? { label: task.label, disabled: paused, run: () => onAskAgent(task.text(request)) } : null;
  }
  if (work.merging.asking) return { label: "Merge now", run: () => void work.merge(work.merging.method, () => work.merging.setAsking(false)) };
  return ownStep(source, "merge") ?? { label: "Merge", run: () => work.merging.setAsking(true) };
}

/** What follows once everything is committed: get what is new, push, ask for a review, merge. */
function serverStep(source: StepSource): NextStep | null {
  const { actions, request, history, paused, total } = source;
  const sync = history?.sync;
  if (request.form.open) return { label: "Open pull request", disabled: !request.form.title.trim(), run: () => void request.submit() };
  if (sync?.behind) {
    return { label: `Get ${plural(sync.behind, "new commit")}`, disabled: paused, run: () => void actions.getCommits("server") };
  }
  if (!sync?.remote && sync?.project_missing && (sync.branch || sync.loose)) {
    return { label: `Add ${plural(sync.project_missing, "commit")} to ${sync.project_branch}`, disabled: paused, run: () => void actions.bringIn() };
  }
  if (sync?.loose) return { label: "Name the branch", run: source.onMoveCommits };
  if (sync?.remote && sync.ahead) {
    return ownStep(source, "push") ?? { label: `Push ${plural(sync.ahead, "commit")}`, run: () => void actions.push() };
  }
  if (request.request) return requestStep(source, request.request);
  if (sync?.main_ahead && sync.branch && sync.branch !== sync.main) {
    const own = ownStep(source, "request");
    if (own) return own;
    if (request.canOpen) return { label: "Open a pull request", run: () => request.form.setOpen(true) };
  }
  return total ? { label: "Commit", disabled: true, run: () => undefined } : null;
}

/** The one thing to do next. */
export function nextStep(source: StepSource): NextStep | null {
  const step = source.draft.chosen.length && !source.request.form.open ? commitStep(source) : serverStep(source);
  return step && { ...step, disabled: step.disabled || source.actions.running || Boolean(source.history?.pending) };
}
