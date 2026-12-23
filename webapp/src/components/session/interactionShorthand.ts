// Mirrors InteractionForm.normalize_shorthand in src/pbi_agent/models/forms.py.
// Conflicting keys and numbers too large to be exact remain for strict rejection.
export function normalizeField(input: unknown): unknown {
  if (!input || typeof input !== "object" || Array.isArray(input)) return input;
  const field: Record<string, unknown> = { ...input };
  if ("value" in field && !("default" in field)) {
    field.default = field.value;
    delete field.value;
  }
  if (field.kind === "table" && "headers" in field && !("options" in field)) {
    field.options = field.headers;
    delete field.headers;
  }
  if (field.kind === "steps" && "items" in field && !("steps" in field)) {
    field.steps = field.items;
    delete field.items;
  }
  if (Array.isArray(field.rows)) {
    field.rows = field.rows.map((row: unknown) => Array.isArray(row)
      ? row.map((cell: unknown) => typeof cell === "number" && Math.abs(cell) <= Number.MAX_SAFE_INTEGER ? String(cell) : cell)
      : row);
  }
  return field;
}

// Saved tool calls keep the model's original arguments, including shorthand.
export function normalizeForm(input: unknown): unknown {
  if (!input || typeof input !== "object" || !("fields" in input) || !Array.isArray(input.fields)) return input;
  return {
    ...input,
    fields: input.fields.map((raw: unknown, index) => {
      const field = normalizeField(raw);
      return field && typeof field === "object" ? { id: `field${index}`, ...field } : field;
    }),
  };
}
