import type { ToolCallMetadata, ToolCallStatus, TimelineToolGroupEntry } from "../../types";

export function toolFailed(metadata?: ToolCallMetadata): boolean {
  if (!metadata) return false;
  if (metadata.success === false || metadata.status === "failed") return true;
  const result = typeof metadata.result === "object" ? metadata.result : null;
  // Older sessions can mark a tool completed despite a handler error.
  if (metadata.error || result?.error) return true;
  return metadata.tool_name === "shell" && shellFailed(metadata, result);
}

function shellFailed(metadata: ToolCallMetadata, result: Record<string, unknown> | null): boolean {
  const exit = metadata.exit_code ?? result?.exit_code;
  return Boolean(
    (typeof exit === "number" && exit !== 0)
    || (metadata.timed_out ?? result?.timed_out)
    || (metadata.interrupted ?? result?.interrupted),
  );
}

export function toolItemStatus({ metadata }: TimelineToolGroupEntry): ToolCallStatus | null {
  if (metadata?.status === "running") return "running";
  if (toolFailed(metadata)) return "failed";
  if (metadata?.status === "completed" || metadata?.success) return "completed";
  return null;
}
