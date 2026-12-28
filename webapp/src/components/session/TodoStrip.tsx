import { useTranslation } from "react-i18next";
import { TruncatedText } from "../TruncatedText";
import { StepBar, StepBarItem } from "../ui/step-bar";
import { TraceIcon } from "../ui/trace";
import { SESSION_COLUMN_CLASS } from "./SessionHeading";
import { TODO_STATUS_META, type TodoItem, type TodoStatus } from "./TodoPanel";
import type { ChatState } from "../workspace/WorkspacePanel";
import type { SessionRoute } from "./useSessionRoute";
import type { useSessionWorkspace } from "./useSessionWorkspace";
import { useTodoItems } from "./useTodoProgress";

type Step = TodoItem & {
  status: Exclude<TodoStatus, "dropped">;
  /** Place in the file, where dropped items count too. */
  index: number;
};

/** Dropped items are not work that is left, so they get no segment. */
function stepsOf(items: readonly TodoItem[]): Step[] {
  return items.flatMap(({ status, text }, index) => (status === "dropped" ? [] : [{ status, text, index }]));
}

/** The step being worked on, else what stands in the way, else what comes next. */
function currentStep(steps: Step[]): Step | undefined {
  for (const status of ["progress", "blocked", "pending"] as const) {
    const step = steps.find((item) => item.status === status);
    if (step) return step;
  }
  return undefined;
}

function StepHint({ step, position, total }: { step: Step; position: number; total: number }) {
  const { t: msg } = useTranslation("ui");
  const { icon: Icon, label, className } = TODO_STATUS_META[step.status];
  return (
    <span className="flex items-start gap-2 text-left">
      <TraceIcon><Icon className={className} /></TraceIcon>
      <span className="flex min-w-0 flex-col gap-0.5">
        <span className="line-clamp-3 wrap-anywhere">{step.text}</span>
        <span className="font-normal text-muted-foreground tabular-nums">
          {msg("session.stepPosition", { value0: position, value1: total, value2: label })}
        </span>
      </span>
    </span>
  );
}

/** Progress of a TODO file: the current step, and one segment per step that names it. */
export function TodoStrip({ items, working, onOpen }: {
  items: readonly TodoItem[];
  /** The agent has not finished its turn. A finished list goes away with it. */
  working: boolean;
  /** Called with the place of an item in the file. */
  onOpen: (index: number) => void;
}) {
  const { t: msg } = useTranslation("ui");
  const steps = stepsOf(items);
  const current = currentStep(steps);
  if (!steps.length || (!current && !working)) return null;
  const text = current?.text ?? msg("session.allStepsDone");
  const done = steps.filter(({ status }) => status === "done").length;
  return (
    <div data-todo-strip="" className={`flex flex-col gap-0.5 px-2 pb-2 ${SESSION_COLUMN_CLASS}`}>
      <div className="flex items-baseline justify-between gap-3">
        <button
          type="button"
          aria-label={msg("session.openTodoAt", { value0: text })}
          aria-controls="workspace-panel"
          className="flex min-w-0 cursor-pointer rounded-sm text-left text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
          onClick={() => onOpen((current ?? steps[steps.length - 1]).index)}
        >
          <TruncatedText transitionKey="todo" tooltipSide="top" className={current?.status === "blocked" ? "text-destructive" : undefined}>
            {text}
          </TruncatedText>
        </button>
        <span className="shrink-0 text-xs text-muted-foreground tabular-nums">{done}/{steps.length}</span>
      </div>
      <StepBar aria-label={msg("session.todoSteps")}>
        {steps.map((step, at) => (
          <StepBarItem
            key={step.index}
            tone={step.status}
            aria-label={msg("common.labelled", { label: TODO_STATUS_META[step.status].label, value: step.text })}
            hint={<StepHint step={step} position={at + 1} total={steps.length} />}
            onPress={() => onOpen(step.index)}
          />
        ))}
      </StepBar>
    </div>
  );
}

/**
 * The strip above the message box. The file belongs to the folder, so a session
 * that has not started, or a sub-agent, does not show it.
 */
export function SessionTodoStrip({ route, workspace, chat, onOpen }: {
  route: SessionRoute;
  workspace: ReturnType<typeof useSessionWorkspace>;
  chat: ChatState;
  onOpen: (index: number) => void;
}) {
  const shown = Boolean(route.routeSessionId) && !route.isSubAgentRoute;
  const path = shown ? workspace.todoFilePaths[0] ?? null : null;
  const items = useTodoItems(path, workspace.workspaceQueryKey, workspace.treeUpdatedAt);
  return <TodoStrip items={items} working={chat.active || chat.asking} onOpen={onOpen} />;
}
