// bun scripts/score_visuals.ts < samples.jsonl
// One fresh-session trial per line: {"model":"...","kind":"bar","source":"..."}.
// Request one visual of the specified kind. Supply the fenced JSON body verbatim,
// or null for a missing/incomplete fence. Measures syntax, not factual accuracy.
import { parseVisual } from "../webapp/src/components/session/visualSchema";

const scores = new Map<string, { trials: number; missing: number; valid: number; matched: number }>();
for (const line of (await Bun.stdin.text()).split("\n")) {
  if (!line.trim()) continue;
  const { model, kind, source } = JSON.parse(line);
  if (typeof model !== "string" || typeof kind !== "string" || (source !== null && typeof source !== "string")) {
    throw new Error("Expected model, kind and source (string or null)");
  }
  const score = scores.get(model) ?? { trials: 0, missing: 0, valid: 0, matched: 0 };
  score.trials++;
  if (source === null) score.missing++;
  const form = source === null ? null : parseVisual(source);
  if (form) score.valid++;
  if (form?.fields.some(field => field.kind === kind)) score.matched++;
  scores.set(model, score);
}
console.log(JSON.stringify(Object.fromEntries(scores), null, 2));
