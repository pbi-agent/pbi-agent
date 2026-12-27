import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import { CheckIcon, XIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import type { FormField, StepItem } from "../../api-types.generated";
import { VisualHeader } from "./VisualParts";

const LABELS = { get done() { return msg("common.done"); }, get active() { return msg("session.inProgress"); }, get pending() { return msg("session.pending"); }, get failed() { return msg("common.failed"); } } as const;

function Marker({ status, number }: { status: StepItem["status"]; number: number }) {
  const frame = "flex size-5 shrink-0 items-center justify-center rounded-full border text-xs tabular-nums [&_svg]:size-3";
  switch (status) {
    case "done": return <span className={cn(frame, "border-transparent bg-(--color-success)/15 text-(--color-success)")}><CheckIcon /></span>;
    case "failed": return <span className={cn(frame, "border-transparent bg-destructive/15 text-destructive")}><XIcon /></span>;
    case "active": return <span className={cn(frame, "border-primary")}><span className="size-2 rounded-full bg-primary" /></span>;
    case "pending": return <span className={frame} />;
    default: return <span className={cn(frame, "text-muted-foreground")}>{number}</span>;
  }
}

function Step({ step, number, last }: { step: StepItem; number: number; last: boolean }) {
  const { status } = step;
  const spoken = status === "done" || status === "pending";
  return (
    <li className="flex min-w-0 gap-3" aria-current={status === "active" ? "step" : undefined}>
      <div className="flex flex-col items-center" aria-hidden="true">
        <Marker status={status} number={number} />
        {!last && <span className="my-1 w-px flex-1 bg-border" />}
      </div>
      <div className={cn("min-w-0 flex-1", !last && "pb-4")}>
        <div className="flex flex-wrap items-baseline gap-x-2">
          <span className={status === "pending" ? "text-muted-foreground" : "font-medium"}>{step.title}</span>
          {status ? (
            <span className={spoken ? "sr-only" : cn("text-xs", status === "failed" ? "text-destructive" : "text-primary")}>
              {LABELS[status]}
            </span>
          ) : null}
        </div>
        {step.detail && <p className="text-muted-foreground">{step.detail}</p>}
      </div>
    </li>
  );
}

export function InteractionSteps({ field }: { field: FormField }) {
  const { t: msg } = useTranslation("ui");
  const steps = field.steps ?? [];
  const tracked = steps.some(({ status }) => status);
  const done = steps.filter(({ status }) => status === "done").length;
  return (
    <section aria-label={field.label} className="flex min-w-0 flex-col gap-2 text-sm wrap-anywhere">
      <VisualHeader label={field.label} note={tracked ? msg("session.ofDone", { value0: done, value1: steps.length }) : null} />
      <ol>
        {steps.map((step, i) => <Step key={i} step={step} number={i + 1} last={i === steps.length - 1} />)}
      </ol>
    </section>
  );
}
