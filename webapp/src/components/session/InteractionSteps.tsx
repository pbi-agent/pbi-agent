import { CircleCheckIcon, CircleDotIcon, CircleIcon, CircleXIcon } from "lucide-react";
import type { FormField, StepItem } from "../../api-types.generated";
import { Badge } from "../ui/badge";

const statuses = {
  done: ["Done", "success", CircleCheckIcon, "text-usage-emerald"],
  active: ["In progress", "default", CircleDotIcon, "text-primary"],
  pending: ["Pending", "secondary", CircleIcon, "text-muted-foreground"],
  failed: ["Failed", "destructive", CircleXIcon, "text-destructive"],
} as const;

function Step({ step, number, last }: { step: StepItem; number: number; last: boolean }) {
  const [label, variant, Icon, color] = step.status ? statuses[step.status] : [];
  return (
    <li className="flex min-w-0 gap-3" aria-current={step.status === "active" ? "step" : undefined}>
      <div className="flex flex-col items-center" aria-hidden="true">
        <span className="flex size-6 shrink-0 items-center justify-center">
          {Icon ? <Icon className={`size-5 ${color}`} />
            : <span className="flex size-6 items-center justify-center rounded-full border text-xs tabular-nums">{number}</span>}
        </span>
        {!last && <span className="my-1 w-px flex-1 bg-border" />}
      </div>
      <div className={`min-w-0 flex-1 ${last ? "" : "pb-4"}`}>
        <div className="flex min-h-6 flex-wrap items-center gap-x-2 gap-y-1">
          <span className={step.status === "pending" ? "text-muted-foreground" : "font-medium"}>{step.title}</span>
          {step.status === "active" || step.status === "failed"
            ? <Badge variant={variant}>{label}</Badge>
            : label && <span className="sr-only">{label}</span>}
        </div>
        {step.detail && <p className="text-muted-foreground">{step.detail}</p>}
      </div>
    </li>
  );
}

export function InteractionSteps({ field }: { field: FormField }) {
  const steps = field.steps ?? [];
  const tracked = steps.some(({ status }) => status);
  const done = steps.filter(({ status }) => status === "done").length;
  return (
    <section aria-label={field.label} className="min-w-0 wrap-anywhere text-sm">
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="font-medium">{field.label}</h3>
        {tracked && <span className="text-xs text-muted-foreground tabular-nums">{done} of {steps.length} done</span>}
      </div>
      <ol>
        {steps.map((step, i) => <Step key={i} step={step} number={i + 1} last={i === steps.length - 1} />)}
      </ol>
    </section>
  );
}
