import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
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

function ToolHeading({ title, description, parameters }: { title: string; description?: string; parameters?: string }) {
  if (parameters === undefined) {
    return (
      <div className="min-w-0 flex-1">
        <div className="font-mono wrap-anywhere text-foreground in-data-steps:hidden">{title}</div>
        {description && <div className="wrap-anywhere">{description}</div>}
      </div>
    );
  }
  return (
    <div className="flex min-w-0 flex-1 items-baseline gap-2" title={parameters ? `${title} · ${parameters}` : title}>
      <span className="truncate font-mono text-foreground in-data-steps:hidden">{title}</span>
      {parameters && <span className="max-w-2/5 shrink-0 truncate in-data-steps:max-w-full in-data-steps:shrink">{parameters}</span>}
    </div>
  );
}

const TOOL_STATUS = () => ({
  running: [msg("session.running"), "running"], failed: [msg("common.failed"), "failed"], done: [msg("common.done"), "completed"],
} as const);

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
  const status = running ? "running" : toolFailed(metadata) ? "failed" : "done";
  const [label, execution] = TOOL_STATUS()[status];
  // The step that opens this card already shows the icon, title and plain success.
  const repeatsStep = status !== "failed" && ![parameters, description, statusLabel, headerAction].some(Boolean);
  return (
    <div
      className="flex min-w-0 flex-col gap-2 text-sm"
      data-tool-result-card="default"
      data-status={status}
    >
      <div
        className={cn(
          "@container/header flex min-w-0 items-center gap-2 text-xs text-muted-foreground",
          repeatsStep && "in-data-steps:hidden",
        )}
        data-tool-header
      >
        <span aria-hidden="true" className="shrink-0 *:size-4 in-data-steps:hidden">{icon}</span>
        <ToolHeading title={title} description={description} parameters={parameters} />
        <span className={cn("flex shrink-0 items-center gap-1 whitespace-nowrap", status === "failed" && "text-destructive")}>
          <span aria-hidden="true" className="inline-flex *:size-4"><ExecutionIcon status={execution} /></span>
          <span className={headerAction ? "@max-sm/header:sr-only" : undefined}>{statusLabel ?? label}</span>
        </span>
        {headerAction}
      </div>
      {children}
      {(metadata?.tool_name || metadata?.call_id) && (
        <div className="flex flex-wrap gap-2 font-mono text-xs wrap-anywhere text-muted-foreground/70">
          <span>{metadata.tool_name}</span>
          {metadata.call_id && <span>{metadata.call_id}</span>}
        </div>
      )}
    </div>
  );
}

export function OutputBlock({ label, value, empty, truncated, tone }: { label: string; value?: string; empty?: string; truncated?: boolean; tone?: "stderr" }) {
  const { t: msg } = useTranslation("ui");
  const displayValue = value && value.length > 0 ? value : empty;
  if (!displayValue) return null;
  return (
    <div className={cn(SECTION_CLASSES, tone === "stderr" && "border-destructive/30")} data-tool-section data-tone={tone}>
      <span className={SECTION_LABEL_CLASSES} data-tool-section-label>{label}{truncated ? ` ${msg("session.truncated")}` : ""}</span>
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
