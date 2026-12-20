import type { ToolCallMetadata, ToolCallStatus, TimelineToolGroupEntry } from "../../types";

export function toolFailed(metadata?: ToolCallMetadata): boolean {
  if (!metadata) return false;
  if (metadata.success === false || metadata.status === "failed") return true;
  if (metadata.tool_name !== "shell") return false;
  const result = typeof metadata.result === "object" ? metadata.result : null;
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
