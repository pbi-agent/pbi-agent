import { useState, type MouseEvent, type ReactNode } from "react";
import { Toolbar } from "radix-ui";
import {
  CircleCheckIcon, CircleDotIcon, CircleIcon, ListChecksIcon, OctagonAlertIcon, type LucideIcon,
} from "lucide-react";
import { cn } from "@/lib/utils";
import type { TodoStatus } from "../../../webapp/src/components/session/TodoPanel";
import { Popover, PopoverContent, PopoverTrigger } from "../../../webapp/src/components/ui/popover";
import { StatusLineItem } from "../../../webapp/src/components/ui/status-line";
import { Tooltip, TooltipContent, TooltipTrigger } from "../../../webapp/src/components/ui/tooltip";

export type Step = { status: Exclude<TodoStatus, "dropped">; text: string };
type VariantProps = { steps: Step[]; onOpen: (index: number) => void };

const META: Record<Step["status"], { icon: LucideIcon; label: string; tone: string; bar: string }> = {
  done: { icon: CircleCheckIcon, label: "Done", tone: "text-primary", bar: "bg-primary" },
  progress: { icon: CircleDotIcon, label: "In progress", tone: "text-primary", bar: "bg-primary/60 motion-safe:animate-pulse" },
  blocked: { icon: OctagonAlertIcon, label: "Blocked", tone: "text-destructive", bar: "bg-destructive" },
  pending: { icon: CircleIcon, label: "Pending", tone: "text-muted-foreground", bar: "bg-muted-foreground/25" },
};

/** The step to name: the one being worked on, else what stands in the way, else what comes next. */
function currentIndex(steps: Step[]) {
  for (const status of ["progress", "blocked", "pending"] as const) {
    const index = steps.findIndex((step) => step.status === status);
    if (index >= 0) return index;
  }
  return steps.length - 1;
}

const countDone = (steps: Step[]) => steps.filter(({ status }) => status === "done").length;

function StepHint({ step, index, total }: { step: Step; index: number; total: number }) {
  const { icon: Icon, label, tone } = META[step.status];
  return (
    <span className="flex items-start gap-2 text-left">
      <Icon aria-hidden="true" className={cn("mt-px size-3.5 shrink-0", tone)} />
      <span className="flex min-w-0 flex-col gap-0.5">
        <span className="line-clamp-3">{step.text}</span>
        <span className="font-normal text-muted-foreground tabular-nums">{index + 1} of {total} · {label}</span>
      </span>
    </span>
  );
}

/** One segment per step. One Tab stop: arrow keys move along, and focus shows the hint like hover does. */
function Segments({ steps, onOpen, className }: VariantProps & { className?: string }) {
  const [active, setActive] = useState<number | null>(null);
  // The segments share the width, so long lists get thinner gaps before they get unreadable.
  const gap = steps.length > 40 ? "gap-px" : steps.length > 14 ? "gap-0.5" : "gap-1.5";
  return (
    <Toolbar.Root aria-label="Todo steps" className={cn("flex min-w-0", gap, className)}>
      {steps.map((step, index) => {
        const press = (event: MouseEvent) => {
          // A finger cannot hover, so a tap shows the hint and only the label opens the list.
          if ((event.nativeEvent as PointerEvent).pointerType !== "touch") return onOpen(index);
          event.preventDefault();
          setActive(index);
        };
        return (
          <Tooltip key={index} open={active === index} onOpenChange={(open) => setActive((now) => (open ? index : now === index ? null : now))}>
            <TooltipTrigger asChild>
              <Toolbar.Button
                type="button"
                aria-label={`${META[step.status].label}: ${step.text}`}
                className="group/step flex h-5 min-w-0 flex-1 cursor-pointer items-center rounded-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
                onClick={press}
              >
                <span className={cn("h-[3px] w-full rounded-full transition-[height,background-color] duration-300 group-hover/step:h-1.5 group-data-[state=delayed-open]/step:h-1.5", META[step.status].bar)} />
              </Toolbar.Button>
            </TooltipTrigger>
            <TooltipContent side="top" sideOffset={4}><StepHint step={step} index={index} total={steps.length} /></TooltipContent>
          </Tooltip>
        );
      })}
    </Toolbar.Root>
  );
}

function CurrentStep({ steps, onOpen, className, children }: VariantProps & { className?: string; children?: ReactNode }) {
  const index = currentIndex(steps);
  const finished = countDone(steps) === steps.length;
  return (
    <button
      type="button"
      aria-label="Open the Todo list"
      onClick={() => onOpen(index)}
      className={cn("flex min-w-0 cursor-pointer items-center gap-2 rounded-sm text-left outline-none focus-visible:ring-2 focus-visible:ring-ring", className)}
    >
      {children}
      <span key={index} className={cn("truncate motion-safe:animate-in motion-safe:fade-in-0 motion-safe:slide-in-from-bottom-1", steps[index].status === "blocked" && "text-destructive")}>
        {finished ? "All steps done" : steps[index].text}
      </span>
    </button>
  );
}

/** A: the reference. Its own line above the message box. */
export function StripAbove(props: VariantProps) {
  if (!props.steps.length) return null;
  return (
    <div className="flex flex-col gap-0.5 px-2 pb-2">
      <div className="flex items-baseline justify-between gap-3">
        <CurrentStep {...props} className="text-sm text-foreground" />
        <span className="shrink-0 text-xs text-muted-foreground tabular-nums">{countDone(props.steps)}/{props.steps.length}</span>
      </div>
      <Segments {...props} />
    </div>
  );
}

/** B: one compact row inside the frame that holds the message box. */
export function RowInDeck(props: VariantProps) {
  if (!props.steps.length) return null;
  const { icon: Icon, tone } = META[props.steps[currentIndex(props.steps)].status];
  return (
    <div className="mb-1 flex h-6 items-center gap-3 px-2 text-xs">
      <CurrentStep {...props} className="flex-1 text-muted-foreground hover:text-foreground">
        <Icon aria-hidden="true" className={cn("size-3.5 shrink-0", tone)} />
      </CurrentStep>
      <Segments {...props} className="w-2/5 max-w-60 shrink-0" />
      <span className="shrink-0 text-muted-foreground tabular-nums">{countDone(props.steps)}/{props.steps.length}</span>
    </div>
  );
}

/** C: a readout in the footer. The steps themselves are one press away. */
export function FooterChip({ steps, onOpen }: VariantProps) {
  const [open, setOpen] = useState(false);
  if (!steps.length) return null;
  const done = countDone(steps);
  const index = currentIndex(steps);
  const blocked = steps[index].status === "blocked";
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <Tooltip>
        <TooltipTrigger asChild>
          <PopoverTrigger asChild>
            <StatusLineItem aria-label={`Todo, ${done} of ${steps.length} done`}>
              <ListChecksIcon aria-hidden="true" className={blocked ? "text-destructive" : undefined} />
              <span className="tabular-nums">{done}/{steps.length}</span>
            </StatusLineItem>
          </PopoverTrigger>
        </TooltipTrigger>
        {open ? null : <TooltipContent side="top"><StepHint step={steps[index]} index={index} total={steps.length} /></TooltipContent>}
      </Tooltip>
      <PopoverContent side="top" align="start" collisionPadding={12} className="max-h-72 gap-0 overflow-y-auto p-1.5">
        {steps.map((step, at) => {
          const { icon: Icon, label, tone } = META[step.status];
          return (
            <button key={at} type="button" onClick={() => { setOpen(false); onOpen(at); }}
              className="flex cursor-pointer items-start gap-2 rounded-md px-2 py-1 text-left text-sm outline-none hover:bg-hover focus-visible:bg-hover">
              <Icon role="img" aria-label={label} className={cn("mt-0.5 size-4 shrink-0", tone)} />
              <span className={step.status === "done" ? "text-muted-foreground" : undefined}>{step.text}</span>
            </button>
          );
        })}
      </PopoverContent>
    </Popover>
  );
}
