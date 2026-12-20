import { useId, useState } from "react";
import { MinusIcon, TrendingDownIcon, TrendingUpIcon } from "lucide-react";
import type { FormField, InteractionForm } from "../../api-types.generated";
import { compactKpi } from "./interactionNumbers";
import { InteractionChart } from "./InteractionChart";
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
  const id = useId();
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
  return (
    <Field>
      <FieldLabel htmlFor={id}>{field.label}{selectable && field.required === false ? " (optional)" : ""}</FieldLabel>
      {selectable && <span role="status">{selected.size} of {allRows.length} selected</span>}
      <Input id={id} type="search" aria-label={`Filter ${field.label}`} placeholder="Filter rows" value={query}
        onKeyDown={(event) => { if (event.key === "Enter") event.preventDefault(); }}
        onChange={(event) => setQuery(event.target.value)} />
      <div className="max-h-80 overflow-auto">
        <Table aria-label={field.label}>
          <TableHeader><TableRow>
            {selectable && <TableHead>
              <Checkbox aria-label={`Select visible rows in ${field.label}`}
                disabled={!rows.length}
                checked={visibleCount === 0 ? false : visibleCount === rows.length ? true : "indeterminate"}
                onCheckedChange={(checked) => update(rows.map(([key]) => key), checked === true)} />
            </TableHead>}
            {field.options?.map((header) => <TableHead key={header}>{header}</TableHead>)}
          </TableRow></TableHeader>
          <TableBody>
            {rows.map((row, i) => <TableRow key={selectable ? row[0] : i}>
              {selectable && <TableCell>
                <Checkbox aria-label={`Select ${row[0]}`} checked={selected.has(row[0])}
                  onCheckedChange={(checked) => update([row[0]], checked === true)} />
              </TableCell>}
              {row.map((cell, j) => <TableCell key={j}>{cell}</TableCell>)}
            </TableRow>)}
          </TableBody>
        </Table>
        {!rows.length && <p role="status">No matching rows</p>}
      </div>
    </Field>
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
      <FieldLegend>{field.label}{optional ? " (optional)" : ""}</FieldLegend>
      <div className="grid gap-3 @md:grid-cols-2">
        {field.rows?.map(([id, title, description]) => {
          const badge = id === field.recommended ? <Badge variant="secondary">Recommended</Badge> : null;
          if (!selectable) {
            return (
              <Card key={id} size="sm">
                <CardHeader>
                  {badge}
                  <CardTitle>{title}</CardTitle>
                  <CardDescription>{description}</CardDescription>
                </CardHeader>
              </Card>
            );
          }
          return (
            <FieldLabel key={id}>
              <Field orientation="horizontal" className="h-full">
                <input type="radio" name={name} value={id} checked={value === id}
                  data-checked={value === id ? "" : undefined} onChange={() => onChange(id)} />
                <FieldContent className="min-w-0">
                  {badge}
                  <FieldTitle>{title}</FieldTitle>
                  <FieldDescription>{description}</FieldDescription>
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
  const { trend } = field;
  const Icon = !trend ? MinusIcon : trend > 0 ? TrendingUpIcon : TrendingDownIcon;
  return (
    <Card size="sm">
      <CardContent>
        <dl>
          <dt className="text-sm text-muted-foreground">{field.label}</dt>
          <dd className="mt-1 flex flex-wrap items-center gap-2">
            <strong className="min-w-0 text-xl tabular-nums" title={String(field.default)}>{compactKpi(String(field.default))}</strong>
            {trend != null && (
              <Badge variant={trend === 0 ? "secondary" : trend > 0 ? "success" : "destructive"}>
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
  kpi: KpiCard,
  cards: ComparisonCards,
  bar: InteractionChart,
  line: InteractionChart,
  donut: InteractionChart,
  note: ({ field }: { field: FormField }) => <div><strong>{field.label}</strong><p className="whitespace-pre-wrap">{String(field.default)}</p></div>,
  metric: ({ field }: { field: FormField }) => <dl><dt>{field.label}</dt><dd><strong>{String(field.default)}</strong></dd></dl>,
  progress: ({ field }: { field: FormField }) => (
    <div className="grid gap-2">
      <span>{field.label}: {String(field.default)}%</span>
      <Progress aria-label={field.label} aria-valuenow={Number(field.default)} value={Number(field.default)} />
    </div>
  ),
  table: ReportTable,
};

export function InteractionSurface({ form }: { form: InteractionForm }) {
  return (
    <Card className="@container my-2 min-w-0 wrap-anywhere">
      <CardHeader>
        <CardTitle>{form.title}</CardTitle>
        {form.description && <CardDescription>{form.description}</CardDescription>}
      </CardHeader>
      <CardContent>
        <div className="grid min-w-0 grid-cols-1 gap-4 @sm:grid-cols-2 @2xl:grid-cols-3">
          {form.fields.map((field) => {
            if (!(field.kind in displayComponents)) return null;
            const Component = displayComponents[field.kind as keyof typeof displayComponents];
            return (
              <div key={field.id} className={field.kind === "kpi" ? "min-w-0" : "col-span-full min-w-0"}>
                <Component field={field} />
              </div>
            );
          })}
        </div>
      </CardContent>
    </Card>
  );
}
