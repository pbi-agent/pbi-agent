const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });

export function compactValue(value: number, raw = String(value)) {
  return Math.abs(value) >= 1000 ? compact.format(value) : raw;
}

export function compactKpi(raw: string) {
  // Only abbreviate unambiguous numeric displays, not free-form KPI text.
  const match = /^([+-]?\p{Sc}?)(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(\p{Sc}?)$/u.exec(raw);
  if (!match) return raw;
  const value = Number(match[2].replaceAll(",", "") + (match[3] ?? ""));
  return Number.isFinite(value) && value >= 1000 ? match[1] + compactValue(value) + match[4] : raw;
}
