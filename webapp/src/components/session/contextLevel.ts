export type ContextLevel = "success" | "warning" | "danger";

/** Severity of context use, as a percentage of the compaction threshold. */
export function contextLevel(percentUsed: number): ContextLevel {
  if (percentUsed >= 85) return "danger";
  if (percentUsed >= 60) return "warning";
  return "success";
}
