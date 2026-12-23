import { useEffect, useId, useRef, useState } from "react";
import { MinusIcon, TrendingDownIcon, TrendingUpIcon } from "lucide-react";
import type { FormField, InteractionForm } from "../../api-types.generated";
import { compactKpi } from "./interactionNumbers";
import { InteractionLayout } from "./InteractionLayout";
import { InteractionChanges, InteractionPreview } from "./InteractionChanges";
import { InteractionChart } from "./InteractionChart";
import { InteractionSteps } from "./InteractionSteps";
import { FilePathText } from "./FilePathText";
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
  const bulk = selectable && <Checkbox aria-label={`Select visible rows in ${field.label}`}
    disabled={!rows.length}
    checked={visibleCount === 0 ? false : visibleCount === rows.length ? true : "indeterminate"}
    onCheckedChange={(checked) => update(rows.map(([key]) => key), checked === true)} />;
  function selection(key: string) {
    return <Checkbox aria-label={`Select ${key}`} checked={selected.has(key)}
      onCheckedChange={(checked) => update([key], checked === true)} />;
  }
  return (
    <div ref={container} className="min-w-0 wrap-anywhere">
      <Field>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <FieldTitle>{field.label}{selectable && field.required === false ? " (optional)" : ""}</FieldTitle>
          <Button type="button" size="xs" variant="outline" onClick={() => setView(cards ? "table" : "cards")}>
            {cards ? "Table view" : "Card view"}
          </Button>
        </div>
        {selectable && <span role="status">{selected.size} of {allRows.length} selected</span>}
        {(selectable || allRows.length > 8) && <Input type="search" aria-label={`Filter ${field.label}`} placeholder="Filter rows" value={query}
          onKeyDown={(event) => { if (event.key === "Enter") event.preventDefault(); }}
          onChange={(event) => setQuery(event.target.value)} />}
        {cards ? (
          <>
            {selectable && <FieldLabel>{bulk} Select visible rows</FieldLabel>}
            <ul aria-label={field.label} className="grid max-h-128 gap-3 overflow-auto p-1">
              {rows.map((row, i) => <li key={selectable ? row[0] : i}>
                <Card size="sm">
                  <CardContent>
                    <div className="flex items-start gap-3">
                      {selectable && selection(row[0])}
                      <dl className="grid min-w-0 gap-2 text-sm">
                        {row.map((cell, j) => <div key={j}>
                          <dt className="text-xs text-muted-foreground">{field.options?.[j]}</dt>
                          <dd><FilePathText text={cell} /></dd>
                        </div>)}
                      </dl>
                    </div>
                  </CardContent>
                </Card>
              </li>)}
            </ul>
          </>
        ) : (
          <div className="min-w-0 [&>[data-slot=table-container]]:max-h-128 [&_thead]:bg-card">
            <Table aria-label={field.label}>
              <TableHeader className="sticky top-0 z-10"><TableRow>
                {selectable && <TableHead>{bulk}</TableHead>}
                {field.options?.map((header) => <TableHead className="whitespace-normal" key={header}>{header}</TableHead>)}
              </TableRow></TableHeader>
              <TableBody>
                {rows.map((row, i) => <TableRow key={selectable ? row[0] : i}>
                  {selectable && <TableCell>{selection(row[0])}</TableCell>}
                  {row.map((cell, j) => <TableCell key={j} className={cell.length <= 16 && !/\s/.test(cell) ? "align-top" : "min-w-24 align-top whitespace-normal"}><FilePathText text={cell} /></TableCell>)}
                </TableRow>)}
              </TableBody>
            </Table>
          </div>
        )}
        {!rows.length && <p role="status">No matching rows</p>}
      </Field>
    </div>
  );
}

function ComparisonCards({ field, value, onChange }: {
  field: FormField;
  value?: FormField["default"];
  onChange?: (id: string) => void;
}) {
  const name = useId();
  const selectable = field.selectable && !!onChange;
  const optional = selectable && field.required === false;
  return (
    <FieldSet className="@container min-w-0">
      <FieldLegend variant="label">{field.label}{optional ? " (optional)" : ""}</FieldLegend>
      <div className="grid gap-3 @md:grid-cols-2">
        {field.rows?.map(([id, title, description]) => {
          const badge = id === field.recommended ? <Badge variant="secondary">Recommended</Badge> : null;
          if (!selectable) {
            return (
              <Card key={id} size="sm">
                <CardHeader>
                  <CardTitle><div className="flex min-h-6 flex-wrap items-center gap-2">{title}{badge}</div></CardTitle>
                  <CardDescription>{description}</CardDescription>
                </CardHeader>
              </Card>
            );
          }
          return (
            <FieldLabel key={id}>
              <Field orientation="horizontal" className="h-full">
                <input type="radio" className="mt-1.5" name={name} value={id} checked={value === id}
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
      {optional && value && <Button type="button" variant="ghost" onClick={() => onChange("")}>Clear selection</Button>}
    </FieldSet>
  );
}

function KpiCard({ field }: { field: FormField }) {
  const { trend, good_trend: goodTrend } = field;
  const variant = !trend || !goodTrend ? "secondary" : (trend > 0) === (goodTrend === "up") ? "success" : "destructive";
  const Icon = !trend ? MinusIcon : trend > 0 ? TrendingUpIcon : TrendingDownIcon;
  return (
    <Card size="sm">
      <CardContent>
        <dl>
          <dt className="text-sm text-muted-foreground">{field.label}</dt>
          <dd className="mt-1 flex flex-wrap items-center gap-2">
            <strong className="min-w-0 text-xl tabular-nums" title={String(field.default)}>{compactKpi(String(field.default))}</strong>
            {trend != null && (
              <Badge variant={variant}>
                <Icon aria-hidden="true" />
                <span className="sr-only">{trend === 0 ? "Unchanged" : trend > 0 ? "Increase" : "Decrease"}</span>
                {trend > 0 ? "+" : ""}{trend}%
              </Badge>
            )}
          </dd>
        </dl>
      </CardContent>
    </Card>
  );
}

export const displayComponents = {
  changes: InteractionChanges,
  preview: InteractionPreview,
  steps: InteractionSteps,
  kpi: KpiCard,
  cards: ComparisonCards,
  bar: InteractionChart,
  line: InteractionChart,
  donut: InteractionChart,
  note: ({ field }: { field: FormField }) => <div><strong>{field.label}</strong><p className="whitespace-pre-wrap"><FilePathText text={String(field.default)} /></p></div>,
  metric: ({ field }: { field: FormField }) => <dl><dt>{field.label}</dt><dd><strong>{String(field.default)}</strong></dd></dl>,
  progress: ({ field }: { field: FormField }) => (
    <div className="grid gap-2">
      <span>{field.label}: {String(field.default)}%</span>
      <Progress aria-label={field.label} aria-valuenow={Number(field.default)} value={Number(field.default)} />
    </div>
  ),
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
    <Card className="@container my-2 min-w-0 wrap-anywhere">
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
