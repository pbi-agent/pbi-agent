import { useEffect, useState } from "react";
import { ArrowRightIcon, EqualIcon, MinusIcon, PlusIcon, RepeatIcon, TrendingDownIcon, TrendingUpIcon, TriangleAlertIcon } from "lucide-react";
import type { ChangeItem, FormField } from "../../api-types.generated";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";

type Status = NonNullable<ChangeItem["status"]>;
const statuses = {
  improvement: ["Improvement", "success", TrendingUpIcon],
  regression: ["Regression", "failed", TrendingDownIcon],
  attention: ["Needs attention", "warning", TriangleAlertIcon],
  unchanged: ["Unchanged", "secondary", EqualIcon],
  neutral: ["Change", "secondary", RepeatIcon],
  added: ["Added", "success", PlusIcon],
  removed: ["Removed", "failed", MinusIcon],
} as const;

function StatusBadge({ status, count }: { status: Status; count?: number }) {
  const [label, variant, Icon] = statuses[status];
  return <Badge variant={variant}><Icon aria-hidden="true" />{label}{count != null && ` (${count})`}</Badge>;
}

function States({ field, before, after }: { field: FormField; before?: string | null; after?: string | null }) {
  const preview = field.kind === "preview";
  function state(label: string, value: string) {
    return (
      <div className="min-w-0 flex-1">
        <dt className="mb-1 text-xs font-medium text-muted-foreground">{label}</dt>
        {preview ? (
          <dd className="grid auto-rows-fr gap-1 rounded-lg border bg-background p-2">
            {value.split("\n").map((line, i) => line.trim()
              ? <div key={i} className="rounded bg-muted px-2 py-1">{line}</div>
              : <div key={i} className="min-h-7 rounded border border-dashed" aria-label="Empty space" />)}
          </dd>
        ) : <dd>{value}</dd>}
      </div>
    );
  }
  return (
    <dl className="flex flex-col gap-2 @md:flex-row @md:gap-4">
      {before && state(field.before_label ?? "Before", before)}
      {before && after && <ArrowRightIcon aria-hidden="true" className="size-4 self-center rotate-90 text-muted-foreground @md:rotate-0" />}
      {after && state(field.after_label ?? "After", after)}
    </dl>
  );
}

export function InteractionChanges({ field }: { field: FormField }) {
  const items = field.items ?? [];
  const [filter, setFilter] = useState<Status | null>(null);
  const counts = new Map<Status, number>();
  for (const { status } of items) {
    if (status) counts.set(status, (counts.get(status) ?? 0) + 1);
  }
  return (
    <section aria-label={field.label} className="@container min-w-0 wrap-anywhere text-sm">
      <h3 className="font-medium">{field.label}</h3>
      {items.length >= 4 && counts.size > 1 && (
        <div className="mt-2 flex flex-wrap gap-2">
          {Array.from(counts, ([status, count]) => (
            <button type="button" key={status} aria-pressed={filter === status} className="rounded-full aria-pressed:ring-2 aria-pressed:ring-ring"
              onClick={() => setFilter(filter === status ? null : status)}>
              <StatusBadge status={status} count={count} />
            </button>
          ))}
          {filter && <Button type="button" size="xs" variant="ghost" onClick={() => setFilter(null)}>Show all</Button>}
        </div>
      )}
      <div className="mt-2 divide-y border-t">
        {items.map((item, index) => (!filter || item.status === filter) && (
          <article key={index} className="grid gap-2 py-3 last:pb-0">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h4 className="font-semibold">{item.title}</h4>
              {item.status && <StatusBadge status={item.status} />}
            </div>
            <States field={field} before={item.before} after={item.after} />
            {item.impact && <p className="rounded-md bg-muted/60 px-3 py-2"><strong>Impact:</strong> {item.impact}</p>}
          </article>
        ))}
      </div>
    </section>
  );
}

export function InteractionPreview({ field }: { field: FormField }) {
  const frames = field.rows ?? [];
  const [index, setIndex] = useState(0);
  const [playing, setPlaying] = useState(false);
  const last = frames.length - 1;
  useEffect(() => {
    if (!playing) return;
    const timer = window.setTimeout(() => {
      setIndex(index + 1);
      if (index + 1 >= last) setPlaying(false);
    }, 1800);
    return () => window.clearTimeout(timer);
  }, [playing, index, last]);
  function jump(next: number) {
    setPlaying(false);
    setIndex(next);
  }
  const [step, before, after] = frames[index];
  return (
    <figure className="@container grid min-w-0 gap-3 wrap-anywhere text-sm">
      <figcaption className="font-medium">{field.label} <Badge variant="secondary">Illustration</Badge></figcaption>
      <p aria-live="polite">{index + 1} of {frames.length}: {step}</p>
      <States field={field} before={before} after={after} />
      <div className="flex flex-wrap gap-2">
        <Button type="button" size="sm" variant="outline" disabled={!index} onClick={() => jump(index - 1)}>Previous</Button>
        <Button type="button" size="sm" onClick={() => {
          if (index === last) setIndex(0);
          setPlaying(!playing);
        }}>{playing ? "Pause" : index === last ? "Replay" : "Play"}</Button>
        <Button type="button" size="sm" variant="outline" disabled={index === last} onClick={() => jump(index + 1)}>Next</Button>
      </div>
    </figure>
  );
}
