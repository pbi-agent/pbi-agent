import { useTranslation } from "react-i18next";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { ArrowDownIcon, ArrowUpIcon, LayoutGridIcon, MinusIcon, TableIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import type { FormField, InteractionForm } from "../../api-types.generated";
import { compactKpi } from "./interactionNumbers";
import { InteractionLayout } from "./InteractionLayout";
import { InteractionChanges, InteractionPreview } from "./InteractionChanges";
import { InteractionChart } from "./InteractionChart";
import { InteractionSteps } from "./InteractionSteps";
import { FilePathText } from "./FilePathText";
import { numericColumns, VisualAction, VisualHeader } from "./VisualParts";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import { Checkbox } from "../ui/checkbox";
import { Field, FieldContent, FieldDescription, FieldLabel, FieldLegend, FieldSet, FieldTitle } from "../ui/field";
import { Input } from "../ui/input";
import { Progress } from "../ui/progress";
import { Table, TableHeader, TableHead, TableRow, TableBody, TableCell } from "../ui/table";

function ReportTable({ field, value, onChange }: {
  field: FormField;
  value?: FormField["default"];
  onChange?: (ids: string[]) => void;
}) {
  const { t: msg } = useTranslation("ui");
  const container = useRef<HTMLDivElement>(null);
  const [view, setView] = useState(field.presentation ?? "auto");
  const [narrow, setNarrow] = useState(false);
  const columns = field.options?.length ?? 0;
  useEffect(() => {
    const node = container.current;
    if (!node || view !== "auto" || columns < 3) return;
    const observer = new ResizeObserver(([entry]) => {
      setNarrow(entry.contentRect.width < Math.min(columns * 144, 640));
    });
    observer.observe(node);
    return () => observer.disconnect();
  }, [columns, view]);
  const cards = view === "cards" || (view === "auto" && narrow);
  const [query, setQuery] = useState("");
  const filter = query.trim().toLowerCase();
  const allRows = field.rows ?? [];
  const numeric = useMemo(() => numericColumns(field.rows ?? [], columns), [field.rows, columns]);
  const rows = allRows.filter((row) => row.some((cell) => cell.toLowerCase().includes(filter)));
  const selectable = field.selectable && !!onChange;
  const selected = new Set(Array.isArray(value) ? value : []);
  const visibleCount = rows.filter(([key]) => selected.has(key)).length;
  function update(keys: string[], checked: boolean) {
    const next = new Set(selected);
    for (const key of keys) {
      if (checked) next.add(key);
      else next.delete(key);
    }
    onChange?.(allRows.map(([key]) => key).filter((key) => next.has(key)));
  }
  // The flex frame keeps the checkbox's hidden form input from adding a scrollbar.
  const bulk = selectable && <span className="flex"><Checkbox aria-label={msg("session.selectVisibleRowsIn", { value0: field.label })}
    disabled={!rows.length}
    checked={visibleCount === 0 ? false : visibleCount === rows.length ? true : "indeterminate"}
    onCheckedChange={(checked) => update(rows.map(([key]) => key), checked === true)} /></span>;
  function selection(key: string) {
    return <span className="flex"><Checkbox aria-label={msg("session.select", { value0: key })} checked={selected.has(key)}
      onCheckedChange={(checked) => update([key], checked === true)} /></span>;
  }
  return (
    <div ref={container} className="min-w-0 wrap-anywhere">
      <Field>
        <VisualHeader
          label={selectable && field.required === false ? msg("session.optional", { value0: field.label }) : field.label}
          note={selectable ? <span role="status">{selected.size} {msg("common.of")} {allRows.length} {msg("session.selected")}</span> : null}
        >
          <VisualAction icon={cards ? TableIcon : LayoutGridIcon} label={cards ? msg("session.tableView") : msg("session.cardView")}
            onClick={() => setView(cards ? "table" : "cards")} />
        </VisualHeader>
        {(selectable || allRows.length > 8) && <Input type="search" aria-label={msg("session.filter", { value0: field.label })} placeholder={msg("session.filterRows")} value={query}
          onKeyDown={(event) => { if (event.key === "Enter") event.preventDefault(); }}
          onChange={(event) => setQuery(event.target.value)} />}
        {cards ? (
          <>
            {selectable && <FieldLabel>{bulk} {msg("session.selectVisibleRows")}</FieldLabel>}
            <ul aria-label={field.label} className="grid max-h-128 gap-3 overflow-auto p-1">
              {rows.map((row, i) => <li key={selectable ? row[0] : i}>
                <div className="flex items-start gap-3 rounded-lg border px-4 py-3">
                  {selectable && selection(row[0])}
                  <dl className="grid min-w-0 gap-2 text-sm">
                    {row.map((cell, j) => <div key={j}>
                      <dt className="text-xs text-muted-foreground">{field.options?.[j]}</dt>
                      <dd><FilePathText text={cell} /></dd>
                    </div>)}
                  </dl>
                </div>
              </li>)}
            </ul>
          </>
        ) : (
          <div className="min-w-0 [&>[data-slot=table-container]]:max-h-128 [&_thead]:bg-(--chart-surface)">
            <Table aria-label={field.label}>
              <TableHeader className="sticky top-0 z-10"><TableRow>
                {selectable && <TableHead>{bulk}</TableHead>}
                {field.options?.map((header, j) => (
                  <TableHead className="whitespace-normal" key={header}>
                    <div className={cn("text-xs text-muted-foreground", numeric[j] && "text-right")}>{header}</div>
                  </TableHead>
                ))}
              </TableRow></TableHeader>
              <TableBody>
                {rows.map((row, i) => <TableRow key={selectable ? row[0] : i}>
                  {selectable && <TableCell>{selection(row[0])}</TableCell>}
                  {row.map((cell, j) => (
                    <TableCell key={j} className={cell.length <= 16 && !/\s/.test(cell) ? "align-top" : "min-w-24 align-top whitespace-normal"}>
                      {numeric[j] ? <div className="text-right tabular-nums">{cell}</div> : <FilePathText text={cell} />}
                    </TableCell>
                  ))}
                </TableRow>)}
              </TableBody>
            </Table>
          </div>
        )}
        {!rows.length && <p role="status">{msg("session.noMatchingRows")}</p>}
      </Field>
    </div>
  );
}

function ComparisonCards({ field, value, onChange }: {
  field: FormField;
  value?: FormField["default"];
  onChange?: (id: string) => void;
}) {
  const { t: msg } = useTranslation("ui");
  const name = useId();
  const selectable = field.selectable && !!onChange;
  const optional = selectable && field.required === false;
  return (
    <FieldSet className="@container min-w-0">
      <FieldLegend variant="label">{optional ? msg("session.optional", { value0: field.label }) : field.label}</FieldLegend>
      <div className="grid gap-3 @md:grid-cols-2">
        {field.rows?.map(([id, title, description]) => {
          const badge = id === field.recommended ? <Badge variant="secondary">{msg("session.recommended")}</Badge> : null;
          if (!selectable) {
            return (
              <div key={id} className="flex min-w-0 flex-col gap-1 rounded-lg border px-4 py-3 text-sm">
                <div className="flex min-h-6 flex-wrap items-center gap-2 font-medium">{title}{badge}</div>
                <p className="text-muted-foreground">{description}</p>
              </div>
            );
          }
          return (
            <FieldLabel key={id}>
              <Field orientation="horizontal" className="h-full">
                <input type="radio" name={name}
                  className="mt-1 size-4 shrink-0 appearance-none rounded-full border border-muted-foreground/60 outline-none checked:border-5 checked:border-primary focus-visible:ring-3 focus-visible:ring-ring/50" value={id} checked={value === id}
                  data-checked={value === id ? "" : undefined} onChange={() => onChange(id)} />
                <FieldContent className="min-w-0">
                  <FieldTitle className="min-h-6 flex-wrap">{title}{badge}</FieldTitle>
                  {description && <FieldDescription>{description}</FieldDescription>}
                </FieldContent>
              </Field>
            </FieldLabel>
          );
        })}
      </div>
      {optional && value && <Button type="button" variant="ghost" onClick={() => onChange("")}>{msg("session.clearSelection")}</Button>}
    </FieldSet>
  );
}

function Kpi({ field }: { field: FormField }) {
  const { t: msg } = useTranslation("ui");
  const { trend, good_trend: goodTrend } = field;
  const tone = !trend || !goodTrend ? "neutral" : (trend > 0) === (goodTrend === "up") ? "good" : "bad";
  const Icon = !trend ? MinusIcon : trend > 0 ? ArrowUpIcon : ArrowDownIcon;
  return (
    <dl className="flex h-full min-w-0 flex-col gap-1 rounded-lg border px-4 py-3">
      <dt className="text-xs text-muted-foreground">{field.label}</dt>
      <dd className="flex flex-wrap items-baseline gap-x-2">
        <strong className="min-w-0 text-xl font-semibold" title={String(field.default)}>{compactKpi(String(field.default))}</strong>
        {trend != null && (
          <span data-tone={tone} className={cn(
            "inline-flex items-center gap-0.5 text-xs font-medium tabular-nums",
            tone === "good" ? "text-(--color-success)" : tone === "bad" ? "text-destructive" : "text-muted-foreground",
          )}>
            <Icon aria-hidden="true" className="size-3" />
            <span className="sr-only">{trend === 0 ? msg("session.unchanged") : trend > 0 ? msg("session.increase") : msg("session.decrease")}</span>
            {trend > 0 ? "+" : ""}{trend}%
          </span>
        )}
      </dd>
    </dl>
  );
}

function Metric({ field }: { field: FormField }) {
  return (
    <dl className="flex min-w-0 flex-col gap-0.5">
      <dt className="text-xs text-muted-foreground">{field.label}</dt>
      <dd className="font-semibold">{String(field.default)}</dd>
    </dl>
  );
}

function ProgressMeter({ field }: { field: FormField }) {
  const value = Number(field.default);
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <div className="flex items-baseline justify-between gap-3 text-sm">
        <span className="min-w-0">{field.label}</span>
        <span className="shrink-0 font-medium tabular-nums">{String(field.default)}%</span>
      </div>
      <Progress aria-label={field.label} aria-valuenow={value} value={value} />
    </div>
  );
}

function Note({ field }: { field: FormField }) {
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <span className="font-medium">{field.label}</span>
      <p className="whitespace-pre-wrap text-muted-foreground"><FilePathText text={String(field.default)} /></p>
    </div>
  );
}

export const displayComponents = {
  changes: InteractionChanges,
  preview: InteractionPreview,
  steps: InteractionSteps,
  kpi: Kpi,
  cards: ComparisonCards,
  bar: InteractionChart,
  line: InteractionChart,
  donut: InteractionChart,
  note: Note,
  metric: Metric,
  progress: ProgressMeter,
  table: ReportTable,
};

export function DisplayFields({ form }: { form: InteractionForm }) {
  return (
    <InteractionLayout form={form}>
      {(field) => {
        if (!Object.hasOwn(displayComponents, field.kind)) return null;
        const Component = displayComponents[field.kind as keyof typeof displayComponents];
        return <Component field={field} />;
      }}
    </InteractionLayout>
  );
}

export function InteractionSurface({ form }: { form: InteractionForm }) {
  return (
    <Card className="@container m-px min-w-0 wrap-anywhere">
      <CardHeader>
        <CardTitle>{form.title}</CardTitle>
        {form.description && <CardDescription>{form.description}</CardDescription>}
      </CardHeader>
      <CardContent>
        <DisplayFields form={form} />
      </CardContent>
    </Card>
  );
}
