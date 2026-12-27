import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import { useEffect, useState } from "react";
import {
  ArrowRightIcon, ChevronLeftIcon, ChevronRightIcon, EqualIcon, MinusIcon, PauseIcon, PlayIcon, PlusIcon,
  RepeatIcon, RotateCcwIcon, TrendingDownIcon, TrendingUpIcon, TriangleAlertIcon,
} from "lucide-react";
import { cn } from "@/lib/utils";
import type { ChangeItem, FormField } from "../../api-types.generated";
import { VisualAction, VisualHeader } from "./VisualParts";

type Status = NonNullable<ChangeItem["status"]>;
const statuses = () => ({
  improvement: [msg("session.improvement"), TrendingUpIcon, "text-(--color-success)"],
  regression: [msg("session.regression"), TrendingDownIcon, "text-destructive"],
  attention: [msg("session.needsAttention"), TriangleAlertIcon, "text-(--color-warning)"],
  unchanged: [msg("session.unchanged"), EqualIcon, "text-muted-foreground"],
  neutral: [msg("session.change"), RepeatIcon, "text-muted-foreground"],
  added: [msg("common.added"), PlusIcon, "text-(--color-success)"],
  removed: [msg("common.removed"), MinusIcon, "text-destructive"],
} as const);

function StatusFilter({ status, count, active, onToggle }: {
  status: Status;
  count: number;
  active: boolean;
  onToggle: () => void;
}) {
  const [label, Icon, color] = statuses()[status];
  return (
    <button type="button" aria-pressed={active} onClick={onToggle}
      className="inline-flex h-6 cursor-pointer items-center gap-1.5 rounded-md px-2 text-xs text-muted-foreground outline-none hover:bg-hover hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring aria-pressed:bg-muted aria-pressed:text-foreground">
      <Icon aria-hidden="true" className={cn("size-3", color)} />
      {label}<span className="tabular-nums">{count}</span>
    </button>
  );
}

function Change({ item, beforeLabel, afterLabel }: { item: ChangeItem; beforeLabel: string; afterLabel: string }) {
  const { t: msg } = useTranslation("ui");
  const [label, Icon, color] = statuses()[item.status ?? "neutral"];
  return (
    <li className="flex min-w-0 gap-3 py-2.5">
      <span className="flex h-5 shrink-0 items-center" title={item.status ? label : undefined}>
        <Icon aria-hidden="true" className={cn("size-3.5", color)} />
      </span>
      <div className="grid min-w-0 flex-1 gap-x-6 gap-y-1 @lg:grid-cols-5">
        <h4 className="font-medium @lg:col-span-2">
          {item.title}{item.status ? <span className="sr-only"> {label}</span> : null}
        </h4>
        <div className="flex min-w-0 flex-col gap-1 @lg:col-span-3">
          <dl className="flex flex-wrap items-baseline gap-x-2">
            {item.before ? <><dt className="sr-only">{beforeLabel}</dt><dd className="text-muted-foreground">{item.before}</dd></> : null}
            {item.before && item.after ? <ArrowRightIcon aria-hidden="true" className="size-3 shrink-0 self-center text-muted-foreground" /> : null}
            {item.after ? <><dt className="sr-only">{afterLabel}</dt><dd>{item.after}</dd></> : null}
          </dl>
          {item.impact ? <p className="text-xs text-muted-foreground"><span className="sr-only">{msg("session.impact")} </span>{item.impact}</p> : null}
        </div>
      </div>
    </li>
  );
}

export function InteractionChanges({ field }: { field: FormField }) {
  const { t: msg } = useTranslation("ui");
  const items = field.items ?? [];
  const [filter, setFilter] = useState<Status | null>(null);
  const beforeLabel = field.before_label ?? msg("session.before");
  const afterLabel = field.after_label ?? msg("session.after");
  const counts = new Map<Status, number>();
  for (const { status } of items) {
    if (status) counts.set(status, (counts.get(status) ?? 0) + 1);
  }
  return (
    <section aria-label={field.label} className="@container min-w-0 text-sm wrap-anywhere">
      <VisualHeader label={field.label} note={<span aria-hidden="true">{beforeLabel} → {afterLabel}</span>} />
      {items.length >= 4 && counts.size > 1 ? (
        <div role="group" aria-label={msg("session.filterByStatus")} className="-ml-2 flex flex-wrap gap-1 pb-1">
          {Array.from(counts, ([status, count]) => (
            <StatusFilter key={status} status={status} count={count} active={filter === status}
              onToggle={() => setFilter(filter === status ? null : status)} />
          ))}
        </div>
      ) : null}
      <ul className="divide-y border-y">
        {items.map((item, index) => (!filter || item.status === filter) && (
          <Change key={index} item={item} beforeLabel={beforeLabel} afterLabel={afterLabel} />
        ))}
      </ul>
    </section>
  );
}

function Frame({ label, value }: { label: string; value: string }) {
  const { t: msg } = useTranslation("ui");
  return (
    <div className="flex min-w-0 flex-1 flex-col gap-1.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="grid flex-1 auto-rows-fr gap-1 rounded-lg border p-2">
        {value.split("\n").map((line, i) => line.trim()
          ? <div key={i} className="rounded-sm bg-muted px-2 py-1">{line}</div>
          : <div key={i} className="min-h-7 rounded-sm border border-dashed" aria-label={msg("session.emptySpace")} />)}
      </dd>
    </div>
  );
}

export function InteractionPreview({ field }: { field: FormField }) {
  const { t: msg } = useTranslation("ui");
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
    <figure className="@container flex min-w-0 flex-col gap-2 text-sm wrap-anywhere">
      <VisualHeader as="figcaption" label={field.label} note="Illustration">
        <VisualAction icon={ChevronLeftIcon} label={msg("common.previous")} disabled={!index} onClick={() => jump(index - 1)} />
        <VisualAction
          icon={playing ? PauseIcon : index === last ? RotateCcwIcon : PlayIcon}
          label={playing ? msg("session.pause") : index === last ? msg("session.replay") : msg("session.play")}
          onClick={() => {
            if (index === last) setIndex(0);
            setPlaying(!playing);
          }}
        />
        <VisualAction icon={ChevronRightIcon} label={msg("common.next")} disabled={index === last} onClick={() => jump(index + 1)} />
      </VisualHeader>
      <div className="flex items-center gap-3">
        <span aria-hidden="true" className="flex gap-1">
          {frames.map((_, i) => <span key={i} className={cn("h-1 w-4 rounded-full transition-colors", i <= index ? "bg-primary" : "bg-muted")} />)}
        </span>
        <p aria-live="polite" className="min-w-0 text-muted-foreground"><span className="sr-only">{index + 1} {msg("common.of")} {frames.length}: </span>{step}</p>
      </div>
      <dl className="flex flex-col gap-3 @md:flex-row">
        <Frame label={field.before_label ?? msg("session.before")} value={before} />
        <Frame label={field.after_label ?? msg("session.after")} value={after} />
      </dl>
    </figure>
  );
}
