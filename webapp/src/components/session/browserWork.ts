import { msg } from "@/i18n";
import type { ToolCallMetadata } from "../../types";
import type { WorkItem } from "./timelineUnits";
import { objectValue, stringValue, toolArguments } from "./toolValues";

export type BrowserRecording = { id: string; title: string; steps: number; video: boolean };

const DETAILS = ["url", "key", "method", "op"] as const;

// The finished call says what it did. Until then, name the action, but never
// the text being typed: it can be a password.
export function browserSummary(metadata: ToolCallMetadata | undefined): string {
  const summary = stringValue(objectValue(metadata?.result)?.summary);
  if (summary) return summary;
  const args = toolArguments(metadata?.arguments) ?? {};
  const action = stringValue(args.action) ?? "browser";
  const detail = DETAILS.map((name) => stringValue(args[name])).find(Boolean);
  return [action[0].toUpperCase() + action.slice(1), detail].filter(Boolean).join(" ");
}

function browserRecording(metadata: ToolCallMetadata | undefined): BrowserRecording | null {
  if (metadata?.tool_name !== "browser_use") return null;
  const recording = objectValue(objectValue(metadata.result)?.recording);
  const id = stringValue(recording?.id);
  if (!recording || !id) return null;
  return {
    id,
    title: stringValue(recording.title) ?? msg("session.browserRecording"),
    steps: Number(recording.steps) || 0,
    video: recording.video === true,
  };
}

// Keyed by ID, so an export replaces the card shown when recording stopped.
export function browserRecordings(items: WorkItem[]): BrowserRecording[] {
  const found = items
    .flatMap((item) => (item.kind === "tool_group" ? item.items : []))
    .map(({ metadata }) => browserRecording(metadata))
    .filter((recording) => recording !== null);
  return [...new Map(found.map((recording) => [recording.id, recording])).values()];
}
