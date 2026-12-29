import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import {
  BotIcon,
  ChevronRightIcon,
  GlobeIcon,
  MonitorIcon,
  SearchIcon,
  SquareIcon,
  TerminalIcon,
} from "lucide-react";
import { CopyShortcut } from "../shared/CopyShortcut";
import { BrowserToolResult } from "./BrowserToolResult";
import { CommandDiagnostics } from "./CommandDiagnostics";
import { OutputBlock, ToolCard, ToolNotice, errorText, formatJson } from "./ToolCard";
import { computerCall } from "./computerActions";
import { ActivityFollow } from "./activityFollow";
import { useContext, useState } from "react";
import { inferShellOutputLanguage } from "@/lib/code-language";
import { cn } from "@/lib/utils";
import type { ToolCallMetadata } from "../../types";
import { sourceKey } from "./turnEvidence";
import { toolFailed } from "./toolStatus";
import { Button } from "../ui/button";
import { Spinner } from "../ui/spinner";
import { todoPresentation, ToolIcon } from "./toolIcons";
import { toolArguments } from "./toolValues";
import { CodeBlock } from "../ui/code-block";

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
  if (toolName === "browser_use") {
    return <BrowserToolResult metadata={metadata} running={running} />;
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
    exitCode !== undefined ? msg("session.exitCodeInline", { value0: exitCode }) : undefined,
    stringValue(task?.intent) || stringValue(task?.command),
  ].filter(Boolean).join(" · ");
}

function shellTiming(metadata: ToolCallMetadata | undefined, args: Record<string, unknown> | undefined) {
  const asyncAfter = timeoutValue(metadata?.async_after_ms) ?? timeoutValue(args?.async_after_ms);
  const yieldTime = timeoutValue(metadata?.yield_time_ms) ?? timeoutValue(args?.yield_time_ms);
  return asyncAfter !== undefined
    ? msg("session.backgroundAfterMs", { value0: asyncAfter })
    : yieldTime ? msg("session.yieldMs", { value0: yieldTime }) : null;
}

function shellRequest(metadata?: ToolCallMetadata) {
  const args = objectValue(metadata?.arguments);
  const command = stringValue(metadata?.command) ?? stringValue(args?.command) ?? msg("session.missingCommand");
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
  if (interrupted) return msg("session.interrupted");
  if (timedOut) return msg("session.timedOut");
  return !running && exitCode ? msg("session.exitCodeLabel", { value0: exitCode }) : undefined;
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
  const { t: msg } = useTranslation("ui");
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
            aria-label={msg("session.stopRunningShellCommand")}
            onClick={() => onInterrupt(callId)}
          >
            {interrupting ? (
              <Spinner data-icon="inline-start" aria-hidden="true" />
            ) : (
              <SquareIcon data-icon="inline-start" aria-hidden="true" className="fill-current" />
            )}
            {interrupting ? msg("session.stopProgress") : msg("common.stopAction")}
          </Button>
        ) : null
      }
    >
      {error ? <ToolNotice tone="error" label={msg("session.error")} value={error} /> : null}
      {!tasks && !running && (stdout || stderr) && (
        <CommandDiagnostics output={`${stdout}\n${stderr}`} cwd={cwd} failed={toolFailed(metadata)} />
      )}
      <div data-terminal-output className="min-w-0 divide-y overflow-hidden rounded-md border bg-background">
        <CodeOutputBlock input label={msg("session.input")} value={command} />
        {tasks ? (
          <CodeOutputBlock label={msg("common.tasks")} value={tasks.map(taskSummary).join("\n")} empty={msg("session.noBackgroundTasks")} />
        ) : (
          <>
            <CodeOutputBlock
              label={msg("session.stdout")}
              follow={running}
              value={stdout}
              empty={msg("session.empty")}
              truncated={Boolean(result?.stdout_truncated)}
              language={stdoutLanguage}
            />
            <CodeOutputBlock
              label={msg("session.stderr")}
              follow={running}
              value={stderr}
              empty={msg("session.empty")}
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
  const { t: msg } = useTranslation("ui");
  const result = objectValue(metadata?.result);
  const args = objectValue(metadata?.arguments);
  const url = stringValue(result?.url) ?? stringValue(args?.url) ?? msg("session.unknownURL");
  const markdown = stringValue(result?.markdown);
  return (
    <ToolCard metadata={metadata} running={running} icon={<GlobeIcon />} title={url} description={msg("session.fetchedAsMarkdown")}>
      {metadata?.error || result?.error ? <ToolNotice tone="error" label={msg("session.error")} value={errorText(metadata?.error ?? result?.error)} /> : null}
      {markdown ? <OutputBlock label="Markdown" value={markdown} truncated={Boolean(result?.markdown_truncated)} /> : null}
      {!markdown && text ? <OutputBlock label={msg("session.summary")} value={text} /> : null}
    </ToolCard>
  );
}

function WebSearchToolResult({ metadata, text, running }: ToolResultProps) {
  const { t: msg } = useTranslation("ui");
  const result = objectValue(metadata?.result);
  const args = objectValue(metadata?.arguments);
  const sources = arrayValue(result?.sources ?? args?.sources);
  const queries = arrayValue(result?.queries ?? args?.queries).map((query) => String(query));
  return (
    <ToolCard metadata={metadata} running={running} icon={<SearchIcon />} title={msg("session.webSearch")} description={queries.join(" · ") || msg("session.searchResults")}>
      {sources.length > 0 ? (
        <div className="flex flex-col gap-2">
          {sources.slice(0, 8).map((source, index) => {
            const record = objectValue(source);
            const title = stringValue(record?.title) ?? stringValue(record?.url) ?? msg("session.source", { value0: index + 1 });
            const url = stringValue(record?.url);
            return (
              <div key={`${url ?? title}-${index}`} className="flex min-w-0 flex-col gap-0.5 rounded-md border border-border bg-background p-3 text-sm text-muted-foreground">
                {url && sourceKey(url) ? <a href={url} target="_blank" rel="noreferrer" className="truncate font-semibold text-foreground hover:text-primary">{title}</a> : <strong className="truncate font-semibold text-foreground">{title}</strong>}
                {stringValue(record?.snippet) ? <span>{stringValue(record?.snippet)}</span> : null}
              </div>
            );
          })}
        </div>
      ) : text ? <OutputBlock label={msg("session.summary")} value={text} /> : null}
    </ToolCard>
  );
}

function computerSteps(steps: string[], result: Record<string, unknown> | undefined, running?: boolean) {
  const done = running ? steps.length : numberValue(result?.done) ?? 0;
  const failedAt = objectValue(result?.failed)?.index;
  return steps.map((step, index) => {
    const outcome = index < done ? "" : index + 1 === failedAt ? " (failed)" : ` ${msg("session.notRun")}`;
    return `${index + 1}. ${step}${outcome}`;
  }).join("\n");
}

function ComputerToolResult({ metadata, running }: ToolResultProps) {
  const { t: msg } = useTranslation("ui");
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
      statusLabel={result?.stopped ? msg("common.stopped") : undefined}
    >
      <ToolNotice tone="error" label={msg("session.error")} value={errorText(metadata?.error ?? result?.error)} />
      {arrayValue(result?.notes).map((note) => (
        <ToolNotice key={String(note)} label="Note" value={String(note)} />
      ))}
      <OutputBlock label="Actions" value={computerSteps(steps, result, running)} />
    </ToolCard>
  );
}

function subAgentRequest(metadata?: ToolCallMetadata) {
  const args = objectValue(metadata?.arguments);
  const task = stringValue(args?.task)?.trim() || stringValue(args?.intent)?.trim() || stringValue(args?.task_instruction) || msg("session.delegatedTask");
  const agentType = stringValue(args?.agent) ?? stringValue(args?.agent_type) ?? "default";
  const description = msg("session.agent", { value0: agentType, value1: args?.background === true ? ` ${msg("session.backgroundSuffix")}` : "" });
  return { task, description };
}

function SubAgentToolResult({ metadata, text, running }: ToolResultProps) {
  const { t: msg } = useTranslation("ui");
  const result = objectValue(metadata?.result);
  const { task, description } = subAgentRequest(metadata);
  const output = stringValue(result?.output) ?? stringValue(result?.message) ?? stringValue(result?.summary);
  return (
    <ToolCard metadata={metadata} running={running} icon={<BotIcon />} title={task} description={description}>
      {metadata?.error || result?.error ? <ToolNotice tone="error" label={msg("session.error")} value={errorText(metadata?.error ?? result?.error)} /> : null}
      {output ? <OutputBlock label={msg("session.result")} value={output} /> : text ? <OutputBlock label={msg("session.summary")} value={text} /> : null}
    </ToolCard>
  );
}

function GenericToolResult({ metadata, text, running }: ToolResultProps) {
  const { t: msg } = useTranslation("ui");
  const toolName = toolNameFor(metadata) || "tool";
  const todo = toolName === "todo" ? todoPresentation(toolArguments(metadata?.arguments)) : null;
  return (
    <ToolCard metadata={metadata} running={running} icon={<ToolIcon name={toolName} action={todo?.action} />}
      title={todo ? msg("workspace.todo") : toolName} description={todo?.label ?? msg("session.toolCallResult")}>
      {metadata?.error ? <ToolNotice tone="error" label={msg("session.error")} value={errorText(metadata.error)} /> : null}
      {metadata?.arguments ? <OutputBlock label="Arguments" value={formatJson(metadata.arguments)} /> : null}
      {metadata?.result ? <OutputBlock label={msg("session.result")} value={formatJson(metadata.result)} /> : text ? <OutputBlock label={msg("session.summary")} value={text} /> : null}
    </ToolCard>
  );
}

function CodeOutputBlock({
  input = false,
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
  input?: boolean;
  follow?: boolean;
  value: string;
  empty?: string;
  truncated?: boolean;
  language?: string;
  path?: string;
  tone?: "stderr";
}) {
  const { t: msg } = useTranslation("ui");
  const { paused } = useContext(ActivityFollow);
  const [collapsed, setCollapsed] = useState(false);
  const longOutput = !input && (value.length > 1500 || value.split("\n", 13).length > 12);
  if (!value && !empty) return null;
  return (
    <div data-tool-section data-tone={tone}>
      <div className="flex min-h-7 items-center gap-2 bg-muted/40 px-2 font-mono text-xs text-muted-foreground">
        {input && <span aria-hidden="true" className="text-usage-emerald">$</span>}
        {longOutput ? (
          <button type="button" data-tool-section-label aria-expanded={!collapsed}
            onClick={() => setCollapsed(!collapsed)} className="flex cursor-pointer items-center gap-1">
            <ChevronRightIcon className={cn("size-3", !collapsed && "rotate-90")} aria-hidden="true" />
            {label}{truncated ? ` ${msg("session.truncated")}` : ""}
          </button>
        ) : (
          <span data-tool-section-label className={tone === "stderr" && value ? "text-usage-amber" : undefined}>
            {label}{truncated ? ` ${msg("session.truncated")}` : ""}
          </span>
        )}
        {value
          ? <CopyShortcut text={value} size="icon-xs" variant="ghost" className="ml-auto" ariaLabel={msg("session.copy", { value0: label.toLowerCase() })} />
          : <span className="opacity-70">{empty}</span>}
      </div>
      {value && (!longOutput || !collapsed) ? (
        <CodeBlock value={value} language={language} path={path} followOutput={follow && !paused} />
      ) : null}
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
