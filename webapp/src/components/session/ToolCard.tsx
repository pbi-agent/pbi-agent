import { type ReactNode } from "react";
import { cn } from "@/lib/utils";
import type { ToolCallMetadata } from "../../types";
import { CodeBlock } from "../ui/code-block";
import { ExecutionIcon } from "./ExecutionTrace";
import { toolFailed } from "./toolStatus";
import { objectValue } from "./toolValues";

const SECTION_CLASSES = "overflow-hidden rounded-md border border-border bg-background";
const SECTION_LABEL_CLASSES =
  "block border-b border-border px-3 py-2 font-mono text-xs text-muted-foreground";

export function ToolCard({ metadata, running, icon, title, description, parameters, statusLabel, headerAction, children }: {
  metadata?: ToolCallMetadata;
  running?: boolean;
  icon: ReactNode;
  title: string;
  description?: string;
  parameters?: string;
  statusLabel?: string;
  headerAction?: ReactNode;
  children: ReactNode;
}) {
  const failed = !running && toolFailed(metadata);
  const label = statusLabel ?? (running ? "Running" : failed ? "Failed" : "Done");
  return (
    <div
      className="flex min-w-0 flex-col gap-2 border-l pl-3 text-sm"
      data-tool-result-card="default"
      data-status={failed ? "failed" : running ? "running" : "done"}
    >
      <div className="@container/header flex min-w-0 items-center gap-2 text-xs text-muted-foreground" data-tool-header>
        <span aria-hidden="true" className="shrink-0 *:size-4">{icon}</span>
        {parameters !== undefined ? (
          <div className="flex min-w-0 flex-1 items-baseline gap-2" title={parameters ? `${title} · ${parameters}` : title}>
            <span className="truncate font-mono text-foreground">{title}</span>
            {parameters && <span className="max-w-2/5 shrink-0 truncate">{parameters}</span>}
          </div>
        ) : (
          <div className="min-w-0 flex-1">
            <div className="font-mono wrap-anywhere text-foreground">{title}</div>
            {description && <div className="wrap-anywhere">{description}</div>}
          </div>
        )}
        <span className={cn("flex shrink-0 items-center gap-1 whitespace-nowrap", failed && "text-destructive")}>
          <span aria-hidden="true" className="inline-flex *:size-4">
            <ExecutionIcon status={failed ? "failed" : running ? "running" : "completed"} />
          </span>
          <span className={headerAction ? "@max-sm/header:sr-only" : undefined}>{label}</span>
        </span>
        {headerAction}
      </div>
      {children}
      {(metadata?.tool_name || metadata?.call_id) && (
        <div className="flex flex-wrap gap-2 font-mono text-xs wrap-anywhere text-muted-foreground">
          <span>{metadata.tool_name}</span>
          {metadata.call_id && <span>{metadata.call_id}</span>}
        </div>
      )}
    </div>
  );
}

export function OutputBlock({ label, value, empty, truncated, tone }: { label: string; value?: string; empty?: string; truncated?: boolean; tone?: "stderr" }) {
  const displayValue = value && value.length > 0 ? value : empty;
  if (!displayValue) return null;
  return (
    <div className={cn(SECTION_CLASSES, tone === "stderr" && "border-destructive/30")} data-tool-section data-tone={tone}>
      <span className={SECTION_LABEL_CLASSES} data-tool-section-label>{label}{truncated ? " · truncated" : ""}</span>
      <CodeBlock value={displayValue} />
    </div>
  );
}

export function ToolNotice({ label, value, tone }: { label: string; value: string; tone?: "error" }) {
  if (!value) return null;
  return (
    <div
      className={cn(
        "flex flex-col gap-1 rounded-md border p-3 text-sm",
        tone === "error"
          ? "border-destructive/30 bg-destructive/5 text-destructive"
          : "border-primary/20 bg-primary/5 text-muted-foreground",
      )}
      data-tone={tone}
    >
      <strong className="font-semibold">{label}</strong>
      <span>{value}</span>
    </div>
  );
}

export function errorText(value: unknown): string {
  if (!value) return "";
  if (typeof value === "string") return value;
  const record = objectValue(value);
  if (record && typeof record.message === "string") return record.message;
  return formatJson(value);
}

export function formatJson(value: unknown): string {
  if (typeof value === "string") return value;
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}
