import * as z from "zod";
import type { InteractionForm } from "../../api-types.generated";

// Inline Markdown never goes through the tool's InteractionForm validator.
const label = z.string().max(200).regex(/\S/);
const common = {
  id: z.string().regex(/^[a-zA-Z][a-zA-Z0-9_]{0,47}$/).optional(),
  label,
  group: label.max(60).refine(name => name.trim() === name).optional(),
};
const states = { before_label: label.optional(), after_label: label.optional() };
const item = z.strictObject({
  title: label, before: label.optional(), after: label.optional(), impact: label.optional(),
  status: z.enum(["improvement", "regression", "attention", "unchanged", "neutral", "added", "removed"]).optional(),
}).refine(value => (value.before || value.status === "added") && (value.after || value.status === "removed"));
const frame = label.refine(text => text.split("\n").length <= 8);
const decimal = label.regex(/^-?[0-9]+(?:\.[0-9]+)?$/).refine(n => Math.abs(Number(n)) <= Number.MAX_SAFE_INTEGER);
const chartValue = z.preprocess(n => typeof n === "number" ? String(n) : n, decimal);
const value = z.union([z.number(), z.string().max(4000)]);
const unique = (values: string[]) => new Set(values).size === values.length;
const uniqueKeys = (rows: string[][]) => unique(rows.map(row => row[0]));
const field = z.discriminatedUnion("kind", [
  z.strictObject({ ...common, kind: z.enum(["note", "metric"]), default: value }),
  z.strictObject({ ...common, kind: z.literal("kpi"), default: value.refine(v => String(v).trim()), trend: z.number().optional() }),
  z.strictObject({ ...common, kind: z.literal("progress"), default: z.number().min(0).max(100) }),
  z.strictObject({ ...common, ...states, kind: z.literal("changes"), items: z.array(item).min(1).max(30) }),
  z.strictObject({ ...common, ...states, kind: z.literal("preview"), rows: z.array(z.tuple([frame, frame, frame])).min(2).max(12) }),
  z.strictObject({
    ...common, kind: z.literal("table"), presentation: z.enum(["auto", "table", "cards"]).optional(),
    options: z.array(label).min(1).max(30).refine(unique), rows: z.array(z.array(label).max(30)).min(1).max(100),
  }).refine(f => f.rows.every(row => row.length === f.options.length)),
  z.strictObject({
    ...common, kind: z.literal("cards"), recommended: label.optional(),
    rows: z.array(z.tuple([label, label, label])).min(2).max(6).refine(uniqueKeys),
  }).refine(f => !f.recommended || f.rows.some(([id]) => id === f.recommended)),
  z.strictObject({
    ...common, kind: z.enum(["bar", "line"]),
    options: z.array(label).length(2).refine(unique).optional(),
    rows: z.array(z.tuple([label, chartValue]).rest(chartValue)).min(2).max(30).refine(uniqueKeys),
  }).refine(f => f.rows.every(row => row.length === (f.options ? 3 : 2))),
  z.strictObject({
    ...common, kind: z.literal("donut"),
    rows: z.array(z.tuple([label, chartValue])).min(2).max(6).refine(uniqueKeys),
  }).refine(f => f.rows.every(([, n]) => Number(n) >= 0)
    && f.rows.some(([, n]) => Number(n) > 0)),
]);
// Normalize only inline shorthand. Conflicting keys remain for strict rejection.
function normalizeField(input: unknown) {
  if (!input || typeof input !== "object" || !("kind" in input)) return input;
  if (input.kind === "table" && "headers" in input && !("options" in input)) {
    const { headers, ...rest } = input;
    return { ...rest, options: headers };
  }
  if ("value" in input && !("default" in input)) {
    const { value, ...rest } = input;
    return { ...rest, default: value };
  }
  return input;
}

const dashboard = z.strictObject({
  mode: z.literal("display").optional(), title: label.optional(), description: z.string().max(500).optional(),
  columns: z.int().min(1).max(3).optional(), layout: z.enum(["sections", "tabs", "accordion"]).optional(),
  fields: z.array(z.preprocess(normalizeField, field)).min(1).max(12),
}).refine(({ layout, fields }) => {
  const groups = new Set(fields.map(f => f.group));
  if (groups.has(undefined)) return !layout && groups.size === 1;
  return groups.size <= 6 && (layout !== "tabs" || groups.size >= 2);
});

export function parseVisual(text: string): InteractionForm | null {
  if (text.length > 32768 || new TextEncoder().encode(text).length > 32768) return null;
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    return null;
  }
  const result = dashboard.safeParse(raw && typeof raw === "object" && "kind" in raw ? { fields: [raw] } : raw);
  if (!result.success) return null;
  const fields = result.data.fields.map((f, index) => ({ ...f, id: f.id ?? `field${index}` }));
  if (!unique(fields.map(f => f.id))) return null;
  return { ...result.data, title: result.data.title ?? "", mode: "display", fields };
}
