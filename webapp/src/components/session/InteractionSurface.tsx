import { useId, useState } from "react";
import type { FormField, InteractionForm } from "../../api-types.generated";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import { Field, FieldLabel } from "../ui/field";
import { Input } from "../ui/input";
import { Progress } from "../ui/progress";
import { Table, TableHeader, TableHead, TableRow, TableBody, TableCell } from "../ui/table";

function ReportTable({ field }: { field: FormField }) {
  const id = useId();
  const [query, setQuery] = useState("");
  const filter = query.trim().toLowerCase();
  const rows = field.rows?.filter((row) => row.some((cell) => cell.toLowerCase().includes(filter)));
  return (
    <Field>
      <FieldLabel htmlFor={id}>{field.label}</FieldLabel>
      <Input id={id} type="search" aria-label={`Filter ${field.label}`} placeholder="Filter rows" value={query}
        onChange={(event) => setQuery(event.target.value)} />
      <div className="max-h-80 overflow-auto">
        <Table aria-label={field.label}>
          <TableHeader><TableRow>
            {field.options?.map((header) => <TableHead key={header}>{header}</TableHead>)}
          </TableRow></TableHeader>
          <TableBody>
            {rows?.map((row, i) => <TableRow key={i}>
              {row.map((cell, j) => <TableCell key={j}>{cell}</TableCell>)}
            </TableRow>)}
          </TableBody>
        </Table>
        {!rows?.length && <p role="status">No matching rows</p>}
      </div>
    </Field>
  );
}

export const displayComponents = {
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
    <Card className="my-2 min-w-0 wrap-anywhere">
      <CardHeader>
        <CardTitle>{form.title}</CardTitle>
        {form.description && <CardDescription>{form.description}</CardDescription>}
      </CardHeader>
      <CardContent>
        <div className="grid min-w-0 gap-4">
          {form.fields.map((field) => {
            if (!(field.kind in displayComponents)) return null;
            const Component = displayComponents[field.kind as keyof typeof displayComponents];
            return <Component key={field.id} field={field} />;
          })}
        </div>
      </CardContent>
    </Card>
  );
}
