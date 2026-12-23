import { MousePointerClickIcon } from "lucide-react";
import type { ToolCallMetadata } from "../../types";
import { OutputBlock, ToolCard, ToolNotice, errorText } from "./ToolCard";
import { browserSummary } from "./browserWork";
import { objectValue, stringValue, toolArguments } from "./toolValues";

// Only what the summary leaves out: scripts and raw commands.
function requestSource(metadata?: ToolCallMetadata): string | undefined {
  const args = toolArguments(metadata?.arguments);
  if (args?.action === "js") return stringValue(args.code);
  if (args?.action !== "cdp") return undefined;
  const params = typeof args.params === "string" ? args.params : JSON.stringify(args.params);
  return [args.method, params].filter(Boolean).join(" ");
}

function Screenshot({ uploadId, page }: { uploadId: string; page: string }) {
  return (
    <img
      src={`/api/uploads/${encodeURIComponent(uploadId)}`}
      alt={`Screenshot of ${page}`}
      loading="lazy"
      className="max-h-96 self-start rounded-md border object-contain"
    />
  );
}

export function BrowserToolResult({ metadata, running }: {
  metadata?: ToolCallMetadata;
  running?: boolean;
}) {
  const result = objectValue(metadata?.result) ?? {};
  const url = stringValue(result.url);
  const uploadId = stringValue(result.tool_image_upload_id);
  const notes = Array.isArray(result.notes) ? result.notes.join("\n") : "";
  return (
    <ToolCard
      metadata={metadata}
      running={running}
      icon={<MousePointerClickIcon />}
      title={browserSummary(metadata)}
      description={url}
    >
      <ToolNotice tone="error" label="Error" value={errorText(metadata?.error ?? result.error)} />
      <OutputBlock label="Input" value={requestSource(metadata)} />
      {uploadId && <Screenshot uploadId={uploadId} page={stringValue(result.title) ?? url ?? "the page"} />}
      <OutputBlock label="Notes" value={notes} />
      <OutputBlock label="Output" value={stringValue(result.output)} />
    </ToolCard>
  );
}
