import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import { useCallback, useEffect, useRef, useState, type ComponentProps } from "react";
import type { Step } from "../../api-types.generated";
import { CircleCheckIcon, CircleDotIcon, CircleIcon, CircleSlashIcon, OctagonAlertIcon, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { StatusLineGroup } from "../ui/status-line";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";
import { TraceIcon, TraceLine, TraceTitle } from "../ui/trace";
import { PanelAction, PanelStatus, PanelWell } from "../workspace/PanelParts";
import { claimFocus } from "../workspace/claimFocus";

export type TodoItem = Required<Step>;
export type TodoStatus = TodoItem["status"];

export const TODO_STATUS_META: Record<TodoStatus, {
  icon: LucideIcon;
  label: string;
  className: string;
  traceStatus?: ComponentProps<typeof TraceLine>["status"];
}> = {
  done: { icon: CircleCheckIcon, get label() { return msg("common.done"); }, className: "text-primary" },
  pending: { traceStatus: "pending", icon: CircleIcon, get label() { return msg("session.pending"); }, className: "text-muted-foreground" },
  progress: { traceStatus: "running", icon: CircleDotIcon, get label() { return msg("session.inProgress"); }, className: "text-primary" },
  blocked: { traceStatus: "error", icon: OctagonAlertIcon, get label() { return msg("session.blocked"); }, className: "text-destructive" },
  dropped: { icon: CircleSlashIcon, get label() { return msg("session.dropped"); }, className: "text-muted-foreground" },
};

type TodoCounts = Record<TodoStatus, number>;

const FILTERS: TodoStatus[] = ["progress", "blocked", "pending", "done", "dropped"];

/** Counts per status. Pressing one shows only those items. */
function TodoFilters({ counts, filter, onChange }: {
  counts: TodoCounts;
  filter: TodoStatus | null;
  onChange: (filter: TodoStatus | null) => void;
}) {
  const { t: msg } = useTranslation("ui");
  return (
    <StatusLineGroup aria-label={msg("session.filterByStatus")} data-todo-counts="">
      {FILTERS.filter(status => counts[status] > 0).map(status => {
        const label = msg(`session.todoFilter.${status}`, { count: counts[status] });
        const { icon: Icon, className } = TODO_STATUS_META[status];
        const active = filter === status;
        return (
          <PanelAction
            key={status}
            label={`${counts[status]} ${label}`}
            hint={active ? msg("session.showAllItems") : msg("session.showOnlyItems", { value0: label })}
            aria-pressed={active}
            onClick={() => onChange(active ? null : status)}
          >
            <Icon aria-hidden="true" className={className} />
            <span className="tabular-nums">{counts[status]}</span>
            <span className="hidden @lg/panel:inline">{label}</span>
          </PanelAction>
        );
      })}
    </StatusLineGroup>
  );
}

const CELL_CLASS: Record<TodoStatus, string> = {
  done: "bg-primary",
  progress: "bg-primary/60 motion-safe:animate-pulse",
  blocked: "bg-destructive",
  pending: "bg-muted-foreground/25",
  dropped: "bg-muted-foreground/10",
};

/** The whole list at a glance: one cell per item, which leads to it. */
function TodoMap({ items, onPick }: { items: TodoItem[]; onPick: (index: number) => void }) {
  const { t: msg } = useTranslation("ui");
  return (
    <div role="group" aria-label={msg("session.items")} className="flex min-w-0 gap-px" data-todo-map="">
      {items.map(({ status, text }, index) => (
        <Tooltip key={index}>
          <TooltipTrigger asChild>
            <button
              type="button"
              tabIndex={-1}
              aria-label={msg("common.labelled", { label: TODO_STATUS_META[status].label, value: text })}
              className="group/cell flex h-4 max-w-8 min-w-0 flex-1 cursor-pointer items-center outline-none"
              onClick={() => onPick(index)}
            >
              <span className={cn("h-1.5 w-full rounded-xs transition-all group-hover/cell:h-3", CELL_CLASS[status])} />
            </button>
          </TooltipTrigger>
          <TooltipContent side="bottom"><span className="line-clamp-2 text-left">{text}</span></TooltipContent>
        </Tooltip>
      ))}
    </div>
  );
}

export function TodoPanel({ items, step, onStepShown }: {
  items: TodoItem[];
  step: number | null;
  onStepShown: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  const [chosen, setChosen] = useState<TodoStatus | null>(null);
  const counts: TodoCounts = { done: 0, pending: 0, progress: 0, blocked: 0, dropped: 0 };
  for (const item of items) counts[item.status]++;
  const filter = chosen && counts[chosen] ? chosen : null;
  const page = useRef<HTMLDivElement>(null);
  useEffect(() => { claimFocus(page.current); }, []);
  const goTo = useCallback((index: number) => {
    setChosen(null);
    requestAnimationFrame(() => {
      const item = page.current?.querySelector<HTMLElement>(`li[data-step="${index}"]`);
      item?.scrollIntoView({ block: "center", behavior: "smooth" });
      item?.toggleAttribute("data-arrived", true);
      window.setTimeout(() => item?.removeAttribute("data-arrived"), 1200);
    });
  }, []);
  useEffect(() => {
    if (step === null) return;
    const frame = requestAnimationFrame(() => { goTo(step); onStepShown(); });
    return () => cancelAnimationFrame(frame);
  }, [step, goTo, onStepShown]);
  return (
    <>
      <PanelWell>
        <div ref={page} tabIndex={0} className="min-h-0 flex-1 overflow-y-auto outline-none">
          <div className="mx-auto flex w-full max-w-3xl flex-col gap-4 px-6 py-5">
            <div className="flex flex-col gap-1.5">
              <p className="text-xs text-muted-foreground" aria-live="polite">
                <span className="text-foreground tabular-nums">{counts.done} {msg("common.of")} {items.length - counts.dropped}</span> {msg("shared.done")}
              </p>
              <TodoMap items={items} onPick={goTo} />
            </div>
            <ol className="min-w-0 text-sm" data-todo-content="">
              {items.map(({ text, status }, index) => {
                if (filter && status !== filter) return null;
                const { icon: Icon, label, className, traceStatus } = TODO_STATUS_META[status];
                return (
                  <li key={index} data-step={index} data-todo-status={status} className="-mx-2 mb-1 rounded-md px-2 py-0.5">
                    <TraceLine block status={traceStatus} className="items-start">
                      <TraceIcon aria-hidden={false} className="mt-0.5">
                        <Icon className={className} role="img" aria-label={label} />
                      </TraceIcon>
                      <TraceTitle block>{status === "dropped" ? <del>{text}</del> : text}</TraceTitle>
                    </TraceLine>
                  </li>
                );
              })}
            </ol>
          </div>
        </div>
      </PanelWell>
      <PanelStatus><TodoFilters counts={counts} filter={filter} onChange={setChosen} /></PanelStatus>
    </>
  );
}
