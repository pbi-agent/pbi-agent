import type { DailyBucket } from "../../types";
export const DAY = 86_400_000;
const modelPalette = ["blue", "violet", "emerald"];
function modelColor(index: number) {
  if (index < modelPalette.length) return `var(--usage-${modelPalette[index]})`;
  // Cycle through lime, purple and blue bands, away from the token hues.
  const extra = index - modelPalette.length;
  const hue =
    [125, 320, 265][extra % 3] + ((Math.floor(extra / 3) * 13.59) % 22);
  return `oklch(68% 0.16 ${hue})`;
}
export type Segment = { name: string; color: string; tokens: number };

// Model identity spans providers. Use the unfiltered catalog to keep colors when narrowing results.
export function usageSeries(
  daily: DailyBucket[],
  models: string[],
  start: string,
  end: string,
  byType: boolean,
  cumulative: boolean,
) {
  const first = Date.parse(start),
    last = Date.parse(end);
  const days = (last - first) / DAY + 1;
  const step = Math.ceil(days / 60);
  const totals = new Map<string | null, number>();
  for (const day of daily)
    for (const row of day.models)
      totals.set(row.model, (totals.get(row.model) ?? 0) + row.tokens);
  const keys = Array.from(totals.keys())
    .filter((key) => totals.get(key))
    .sort((a, b) => (totals.get(b) ?? 0) - (totals.get(a) ?? 0));
  const catalog = Array.from(new Set([...models, ...keys])).sort();
  const modelSegments = keys.map((key) => ({
    name: key ?? "Unknown model",
    color: modelColor(catalog.indexOf(key)),
    tokens: totals.get(key) ?? 0,
  }));
  const types = [
    { name: "Uncached input", color: "var(--usage-amber)", tokens: 0 },
    { name: "Output", color: "var(--usage-rose)", tokens: 0 },
    { name: "Cache", color: "var(--usage-cyan)", tokens: 0 },
  ];
  const segments = byType ? types : modelSegments;
  const bars = Array.from({ length: Math.ceil(days / step) }, (_, i) => {
    const from = first + i * step * DAY;
    return {
      from,
      to: Math.min(last, from + (step - 1) * DAY),
      tokens: 0,
      cumulative: 0,
      runs: 0,
      cost: 0,
      parts: segments.map(() => 0),
    };
  });
  const indexes = new Map(keys.map((key, i) => [key, i]));
  for (const day of daily) {
    const bar = bars[Math.floor((Date.parse(day.date) - first) / (step * DAY))];
    if (!bar) continue;
    bar.tokens += day.tokens;
    bar.runs += day.runs;
    bar.cost += day.cost;
    // Input already includes cached reads. Reasoning is part of output.
    const counts = [
      day.input_tokens - day.cached_tokens,
      day.output_tokens,
      day.cached_tokens,
    ];
    counts.forEach((value, i) => {
      types[i].tokens += value;
      if (byType) bar.parts[i] += value;
    });
    if (!byType)
      for (const row of day.models) {
        const i = indexes.get(row.model);
        if (i !== undefined) bar.parts[i] += row.tokens;
      }
  }
  bars.forEach((bar, i) => {
    const prev = bars[i - 1];
    bar.cumulative = bar.tokens + (prev?.cumulative ?? 0);
    if (cumulative && prev)
      bar.parts = bar.parts.map((value, j) => value + prev.parts[j]);
  });
  return { bars, step, days, segments, types, modelSegments };
}
