import {
  BotIcon,
  ChevronRightIcon,
  GlobeIcon,
  MonitorIcon,
  SearchIcon,
  SquareIcon,
  TerminalIcon,
  WrenchIcon,
} from "lucide-react";
import { CopyShortcut } from "../shared/CopyShortcut";
import { CommandDiagnostics } from "./CommandDiagnostics";
import { computerCall } from "./computerActions";
import { ActivityFollow } from "./activityFollow";
import { useContext, useState, type ReactNode } from "react";
import { inferShellOutputLanguage } from "@/lib/code-language";
import { cn } from "@/lib/utils";
import type { ToolCallMetadata } from "../../types";
import { sourceKey } from "./turnEvidence";
import { toolFailed } from "./toolStatus";
import { ExecutionIcon } from "./ExecutionTrace";
import { Button } from "../ui/button";
import { Spinner } from "../ui/spinner";
import { isKnownTool, toolIcons } from "./toolIcons";
import { CodeBlock } from "../ui/code-block";

const SECTION_CLASSES = "overflow-hidden rounded-md border border-border bg-background";
const SECTION_LABEL_CLASSES =
  "block border-b border-border px-3 py-2 font-mono text-xs text-muted-foreground";

type ToolResultProps = {
  metadata?: ToolCallMetadata;
  text: string;
  running?: boolean;
  interrupting?: boolean;
  onInterrupt?: (callId: string) => void;
};

export function ToolResult({
  metadata,
  text,
  running = false,
  interrupting = false,
  onInterrupt,
}: ToolResultProps) {
  const toolName = toolNameFor(metadata);
  if (toolName === "shell") {
    return (
      <ShellToolResult
        metadata={metadata}
        text={text}
        running={running}
        interrupting={interrupting}
        onInterrupt={onInterrupt}
      />
    );
  }
  if (toolName === "read_web_url") {
    return <ReadWebUrlToolResult metadata={metadata} text={text} running={running} />;
  }
  if (toolName === "web_search") {
    return <WebSearchToolResult metadata={metadata} text={text} running={running} />;
  }
  if (toolName === "computer") {
    return <ComputerToolResult metadata={metadata} text={text} running={running} />;
  }
  if (toolName === "sub_agent") {
    return <SubAgentToolResult metadata={metadata} text={text} running={running} />;
  }

  return <GenericToolResult metadata={metadata} text={text} running={running} />;
}

function taskSummary(value: unknown): string {
  const task = objectValue(value);
  const exitCode = numberValue(task?.exit_code);
  return [
    stringValue(task?.task_id),
    stringValue(task?.status),
    exitCode !== undefined ? `exit ${exitCode}` : undefined,
    stringValue(task?.intent) || stringValue(task?.command),
  ].filter(Boolean).join(" · ");
}

function shellTiming(metadata: ToolCallMetadata | undefined, args: Record<string, unknown> | undefined) {
  const asyncAfter = timeoutValue(metadata?.async_after_ms) ?? timeoutValue(args?.async_after_ms);
  const yieldTime = timeoutValue(metadata?.yield_time_ms) ?? timeoutValue(args?.yield_time_ms);
  return asyncAfter !== undefined
    ? `background after ${asyncAfter}ms`
    : yieldTime ? `yield ${yieldTime}ms` : null;
}

function shellRequest(metadata?: ToolCallMetadata) {
  const args = objectValue(metadata?.arguments);
  const command = stringValue(metadata?.command) ?? stringValue(args?.command) ?? "<missing command>";
  const intent = stringValue(metadata?.intent) ?? stringValue(args?.intent);
  const cwd = stringValue(metadata?.working_directory) ?? stringValue(args?.working_directory) ?? ".";
  const timing = shellTiming(metadata, args);
  return {
    command,
    cwd,
    title: intent?.trim() || command,
    parameters: [cwd === "." ? null : cwd, timing].filter(Boolean).join(" · "),
  };
}

function shellStatus(
  metadata: ToolCallMetadata | undefined,
  result: Record<string, unknown> | undefined,
  running?: boolean,
) {
  const exitCode = typeof metadata?.exit_code === "number" || metadata?.exit_code === null
    ? metadata.exit_code
    : numberOrNull(result?.exit_code);
  const timedOut = Boolean(metadata?.timed_out ?? result?.timed_out);
  const interrupted = Boolean(metadata?.interrupted ?? result?.interrupted);
  if (interrupted) return "Interrupted";
  if (timedOut) return "Timed out";
  return !running && exitCode ? `Exit ${exitCode}` : undefined;
}

function shellOutput(metadata?: ToolCallMetadata) {
  const result = objectValue(metadata?.result);
  const tasks = Array.isArray(result?.tasks) ? result.tasks : undefined;
  const stdout = stringValue(result?.stdout) ?? "";
  const stderr = stringValue(result?.stderr) ?? "";
  const error = errorText(metadata?.error ?? result?.error);
  return { result, tasks, stdout, stderr, error };
}

function ShellToolResult({
  metadata,
  running,
  interrupting,
  onInterrupt,
}: ToolResultProps) {
  const { command, cwd, title, parameters } = shellRequest(metadata);
  const { result, tasks, stdout, stderr, error } = shellOutput(metadata);
  const stdoutLanguage = inferShellOutputLanguage(command);
  const callId = metadata?.call_id;

  return (
    <ToolCard
      metadata={metadata}
      running={running}
      icon={<TerminalIcon />}
      title={title}
      parameters={parameters}
      statusLabel={shellStatus(metadata, result, running)}
      headerAction={
        running && callId && onInterrupt ? (
          <Button
            type="button"
            variant="destructive"
            size="xs"
            disabled={interrupting}
            aria-label="Stop running shell command"
            onClick={() => onInterrupt(callId)}
          >
            {interrupting ? (
              <Spinner data-icon="inline-start" aria-hidden="true" />
            ) : (
              <SquareIcon data-icon="inline-start" aria-hidden="true" className="fill-current" />
            )}
            {interrupting ? "Stopping…" : "Stop"}
          </Button>
        ) : null
      }
    >
      {error ? <ToolNotice tone="error" label="Error" value={error} /> : null}
      {!tasks && !running && (stdout || stderr) && (
        <CommandDiagnostics output={`${stdout}\n${stderr}`} cwd={cwd} failed={toolFailed(metadata)} />
      )}
      <div data-terminal-output className="min-w-0 divide-y overflow-hidden rounded-md border bg-background">
        <CodeOutputBlock label="Input" value={command} />
        {tasks ? (
          <CodeOutputBlock label="Tasks" value={tasks.map(taskSummary).join("\n")} empty="No background tasks" />
        ) : (
          <>
            <CodeOutputBlock
              label="Stdout"
              follow={running}
              value={stdout}
              empty="(empty)"
              truncated={Boolean(result?.stdout_truncated)}
              language={stdoutLanguage}
            />
            <CodeOutputBlock
              label="Stderr"
              follow={running}
              value={stderr}
              empty="(empty)"
              truncated={Boolean(result?.stderr_truncated)}
              tone="stderr"
            />
          </>
        )}
      </div>
    </ToolCard>
  );
}

function ReadWebUrlToolResult({ metadata, text, running }: ToolResultProps) {
  const result = objectValue(metadata?.result);
  const args = objectValue(metadata?.arguments);
  const url = stringValue(result?.url) ?? stringValue(args?.url) ?? "Unknown URL";
  const markdown = stringValue(result?.markdown);
  return (
    <ToolCard metadata={metadata} running={running} icon={<GlobeIcon />} title={url} description="Fetched as Markdown">
      {metadata?.error || result?.error ? <ToolNotice tone="error" label="Error" value={errorText(metadata?.error ?? result?.error)} /> : null}
      {markdown ? <OutputBlock label="Markdown" value={markdown} truncated={Boolean(result?.markdown_truncated)} /> : null}
      {!markdown && text ? <OutputBlock label="Summary" value={text} /> : null}
    </ToolCard>
  );
}

function WebSearchToolResult({ metadata, text, running }: ToolResultProps) {
  const result = objectValue(metadata?.result);
  const args = objectValue(metadata?.arguments);
  const sources = arrayValue(result?.sources ?? args?.sources);
  const queries = arrayValue(result?.queries ?? args?.queries).map((query) => String(query));
  return (
    <ToolCard metadata={metadata} running={running} icon={<SearchIcon />} title="Web search" description={queries.join(" · ") || "Search results"}>
      {sources.length > 0 ? (
        <div className="flex flex-col gap-2">
          {sources.slice(0, 8).map((source, index) => {
            const record = objectValue(source);
            const title = stringValue(record?.title) ?? stringValue(record?.url) ?? `Source ${index + 1}`;
            const url = stringValue(record?.url);
            return (
              <div key={`${url ?? title}-${index}`} className="flex min-w-0 flex-col gap-0.5 rounded-md border border-border bg-background p-3 text-sm text-muted-foreground">
                {url && sourceKey(url) ? <a href={url} target="_blank" rel="noreferrer" className="truncate font-semibold text-foreground hover:text-primary">{title}</a> : <strong className="truncate font-semibold text-foreground">{title}</strong>}
                {stringValue(record?.snippet) ? <span>{stringValue(record?.snippet)}</span> : null}
              </div>
            );
          })}
        </div>
      ) : text ? <OutputBlock label="Summary" value={text} /> : null}
    </ToolCard>
  );
}

function computerSteps(steps: string[], result: Record<string, unknown> | undefined, running?: boolean) {
  const done = running ? steps.length : numberValue(result?.done) ?? 0;
  const failedAt = objectValue(result?.failed)?.index;
  return steps.map((step, index) => {
    const outcome = index < done ? "" : index + 1 === failedAt ? " (failed)" : " (not run)";
    return `${index + 1}. ${step}${outcome}`;
  }).join("\n");
}

function ComputerToolResult({ metadata, running }: ToolResultProps) {
  const { intent, target, steps } = computerCall(metadata?.arguments);
  const result = objectValue(metadata?.result);
  const window = stringValue(result?.window);
  return (
    <ToolCard
      metadata={metadata}
      running={running}
      icon={<MonitorIcon />}
      title={intent}
      description={window ? `${target} · ${window}` : target}
      statusLabel={result?.stopped ? "Stopped" : undefined}
    >
      <ToolNotice tone="error" label="Error" value={errorText(metadata?.error ?? result?.error)} />
      {arrayValue(result?.notes).map((note) => (
        <ToolNotice key={String(note)} label="Note" value={String(note)} />
      ))}
      <OutputBlock label="Actions" value={computerSteps(steps, result, running)} />
    </ToolCard>
  );
}

function subAgentRequest(metadata?: ToolCallMetadata) {
  const args = objectValue(metadata?.arguments);
  const task = stringValue(args?.task)?.trim() || stringValue(args?.intent)?.trim() || stringValue(args?.task_instruction) || "Delegated task";
  const agentType = stringValue(args?.agent) ?? stringValue(args?.agent_type) ?? "default";
  const description = `Agent · ${agentType}${args?.background === true ? " · Background" : ""}`;
  return { task, description };
}

function SubAgentToolResult({ metadata, text, running }: ToolResultProps) {
  const result = objectValue(metadata?.result);
  const { task, description } = subAgentRequest(metadata);
  const output = stringValue(result?.output) ?? stringValue(result?.message) ?? stringValue(result?.summary);
  return (
    <ToolCard metadata={metadata} running={running} icon={<BotIcon />} title={task} description={description}>
      {metadata?.error || result?.error ? <ToolNotice tone="error" label="Error" value={errorText(metadata?.error ?? result?.error)} /> : null}
      {output ? <OutputBlock label="Result" value={output} /> : text ? <OutputBlock label="Summary" value={text} /> : null}
    </ToolCard>
  );
}

function GenericToolResult({ metadata, text, running }: ToolResultProps) {
  const toolName = toolNameFor(metadata) || "tool";
  const Icon = isKnownTool(toolName) ? toolIcons[toolName] : WrenchIcon;
  return (
    <ToolCard metadata={metadata} running={running} icon={<Icon />} title={toolName} description="Tool call result">
      {metadata?.error ? <ToolNotice tone="error" label="Error" value={errorText(metadata.error)} /> : null}
      {metadata?.arguments ? <OutputBlock label="Arguments" value={formatJson(metadata.arguments)} /> : null}
      {metadata?.result ? <OutputBlock label="Result" value={formatJson(metadata.result)} /> : text ? <OutputBlock label="Summary" value={text} /> : null}
    </ToolCard>
  );
}

function ToolCard({ metadata, running, icon, title, description, parameters, statusLabel, headerAction, children }: {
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

function OutputBlock({ label, value, empty, truncated, tone }: { label: string; value?: string; empty?: string; truncated?: boolean; tone?: "stderr" }) {
  const displayValue = value && value.length > 0 ? value : empty;
  if (!displayValue) return null;
  return (
    <div className={cn(SECTION_CLASSES, tone === "stderr" && "border-destructive/30")} data-tool-section data-tone={tone}>
      <span className={SECTION_LABEL_CLASSES} data-tool-section-label>{label}{truncated ? " · truncated" : ""}</span>
      <CodeBlock value={displayValue} />
    </div>
  );
}

function CodeOutputBlock({
  follow,
  label,
  value,
  empty,
  truncated,
  language,
  path,
  tone,
}: {
  label: string;
  follow?: boolean;
  value: string;
  empty?: string;
  truncated?: boolean;
  language?: string;
  path?: string;
  tone?: "stderr";
}) {
  const { paused } = useContext(ActivityFollow);
  const [collapsed, setCollapsed] = useState(false);
  const longOutput = label !== "Input" && (value.length > 1500 || value.split("\n", 13).length > 12);
  const displayValue = value && value.length > 0 ? value : empty;
  if (!displayValue) return null;
  // Skip syntax highlighting on the placeholder string so we don't request a
  // grammar load just to render `(empty)`.
  const effectiveLanguage = value && value.length > 0 ? language : undefined;
  const effectivePath = value && value.length > 0 ? path : undefined;
  return (
    <div data-tool-section data-tone={tone}>
      <div className="flex min-h-7 items-center gap-2 bg-muted/40 px-2 font-mono text-xs text-muted-foreground">
        {label === "Input" && <span aria-hidden="true" className="text-usage-emerald">$</span>}
        {longOutput ? (
          <button type="button" data-tool-section-label aria-expanded={!collapsed}
            onClick={() => setCollapsed(!collapsed)} className="flex cursor-pointer items-center gap-1">
            <ChevronRightIcon className={cn("size-3", !collapsed && "rotate-90")} aria-hidden="true" />
            {label}{truncated ? " · truncated" : ""}
          </button>
        ) : (
          <span data-tool-section-label className={tone === "stderr" && value ? "text-usage-amber" : undefined}>
            {label}{truncated ? " · truncated" : ""}
          </span>
        )}
        {value && <CopyShortcut text={value} size="icon-xs" variant="ghost" className="ml-auto" ariaLabel={`Copy ${label.toLowerCase()}`} />}
      </div>
      {(!longOutput || !collapsed) && (
        <CodeBlock value={displayValue} language={effectiveLanguage} path={effectivePath} followOutput={follow && !paused} />
      )}
    </div>
  );
}

function ToolNotice({ label, value, tone }: { label: string; value: string; tone?: "error" }) {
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

function toolNameFor(metadata: ToolCallMetadata | undefined): string {
  return typeof metadata?.tool_name === "string" ? metadata.tool_name : "";
}

function objectValue(value: unknown): Record<string, unknown> | undefined {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown>
    : undefined;
}

function arrayValue(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function stringValue(value: unknown): string | undefined {
  return typeof value === "string" ? value : undefined;
}

function numberValue(value: unknown): number | undefined {
  return typeof value === "number" ? value : undefined;
}

function timeoutValue(value: unknown): number | string | undefined {
  return typeof value === "number" || typeof value === "string" ? value : undefined;
}

function numberOrNull(value: unknown): number | null | undefined {
  return typeof value === "number" || value === null ? value : undefined;
}

function errorText(value: unknown): string {
  if (!value) return "";
  if (typeof value === "string") return value;
  const record = objectValue(value);
  if (record && typeof record.message === "string") return record.message;
  return formatJson(value);
}

function formatJson(value: unknown): string {
  if (typeof value === "string") return value;
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}
