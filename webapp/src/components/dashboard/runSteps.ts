import { msg } from "@/i18n";
import type { ObservabilityEventSummary } from "@/types";
import { toolLabel } from "../session/runActivity";
import type { TraceSpan } from "../session/runTrace";

export type Step = TraceSpan & { event: ObservabilityEventSummary };
export function hasEvent(span: TraceSpan): span is Step {
  return span.event != null;
}
export function isCall(step: Step) {
  return step.event.event_type === "tool_call" || step.event.event_type === "model_call";
}
export function stepTitle(step: Step) {
  if (step.type === "tool") return toolLabel(step.event);
  if (step.type === "chat") return `${msg("runAnalysis.call")} · ${step.label}`;
  return step.label;
}
export function tokenSplit(step: Step) {
  const input = Math.max(0, step.event.prompt_tokens ?? 0);
  const cached = step.event.cached_input_tokens;
  if (cached == null) return { input, cached: null, fresh: null };
  const clamped = Math.min(input, Math.max(cached, 0));
  return { input, cached: clamped, fresh: input - clamped };
}
export function repeats(steps: Step[], selected: Step) {
  if (selected.type !== "tool") return [];
  const first = selected.event.repeat_of ?? selected.event.step_index;
  return steps.filter((s) => s.type === "tool" && (s.event.repeat_of ?? s.event.step_index) === first);
}
