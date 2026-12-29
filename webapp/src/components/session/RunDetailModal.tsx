import { Link, useSearchParams } from "react-router-dom";
import { ToolIcon } from "./toolIcons";
import { runPath, traceLabel } from "./runActivity";
import { useTranslation } from "react-i18next";
import { decimal, locale, usd } from "@/i18n/format";
import { msg } from "@/i18n";
import { createContext, useContext, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  BotIcon,
  BrainIcon,
  ChevronRightIcon,
  CircleDollarSignIcon,
  ClockIcon,
  DatabaseIcon,
  ServerIcon,
  TriangleAlertIcon,
  WrenchIcon,
} from "lucide-react";
import { fetchRunDetail, fetchRunEvent } from "../../api";
import type { ObservabilityEventSummary, RunDetail, RunSession } from "../../types";
import { Button } from "../ui/button";
import jsonStyles from "./RunJson.module.css";
import { RunJson } from "./RunJson";
import { CodeBlock } from "../ui/code-block";
import { Separator } from "../ui/separator";
import { FormDialog } from "../ui/form-dialog";
import { LoadingSpinner } from "../shared/LoadingSpinner";
import { CopyShortcut } from "../shared/CopyShortcut";
import { Alert, AlertDescription } from "../ui/alert";
import { StatusPill } from "../shared/StatusPill";
import { Badge } from "../ui/badge";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "../ui/collapsible";
import { TruncatedText } from "../TruncatedText";
import {
  buildRunTrace,
  countSpans,
  formatSpanDuration,
  spanTokens,
  type TraceSpan,
  type TraceSpanType,
} from "./runTrace";

export function RunDetailModal({
  runSessionId,
  onClose,
  scope,
}: {
  runSessionId: string;
  onClose: () => void;
  scope?: "workspace" | "global";
}) {
  const { t: msg } = useTranslation("ui");
  const [params] = useSearchParams();
  const detailQuery = useRunDetail(runSessionId, scope);

  return (
    <FormDialog
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={msg("session.runDetail")}
      size="wide"
    >
      <div className="flex min-w-0 flex-col gap-4">
        {detailQuery.isLoading ? (
          <div className="flex items-center justify-center p-8">
            <LoadingSpinner size="md" />
          </div>
        ) : detailQuery.isError ? (
          <div className="p-5 text-center text-sm text-destructive">{msg("session.failedToLoadRunDetails")}</div>
        ) : detailQuery.data ? (
          <>
            <Button asChild size="sm" variant="outline" className="self-end">
              <Link to={runPath(runSessionId, scope, scope ? params : undefined)}>{msg("runAnalysis.open")} ↗</Link>
            </Button>
            <RunSummary run={detailQuery.data.run} />
            <TraceTimeline detail={detailQuery.data} scope={scope} />
          </>
        ) : null}
      </div>
    </FormDialog>
  );
}

export function useRunDetail(runSessionId: string, scope: RunScope) {
  return useQuery({
    queryKey: ["run-detail", runSessionId, scope],
    queryFn: () => fetchRunDetail(runSessionId, scope),
    refetchInterval: (query) => {
      const run = query.state.data?.run;
      return run && isRunActive(run.status) ? 2_000 : false;
    },
  });
}

function isRunActive(status: string): boolean {
  return !["completed", "interrupted", "ended", "failed", "stale"].includes(status);
}

function RunSummary({ run }: { run: RunSession }) {
  const { t: msg } = useTranslation("ui");
  const durationLabel = run.total_duration_ms != null
    ? formatSpanDuration(run.total_duration_ms)
    : "--";
  const costLabel = run.estimated_cost_usd > 0
    ? usd(run.estimated_cost_usd, 4)
    : "--";
  const agentLabel = run.agent_name ?? run.agent_type ?? "--";
  const providerLabel = run.provider ?? "--";
  const modelLabel = run.model ?? "--";
  const reasoningEffort = run.reasoning_effort?.trim();
  const reasoningEffortLabel = reasoningEffort && reasoningEffort.toLowerCase() !== "none"
    ? reasoningEffort
    : null;
  const hasTimeline = Boolean(run.started_at || run.ended_at);

  return (
    <section
      className="flex flex-col overflow-hidden rounded-lg border border-border bg-muted/40"
      aria-label={msg("session.runSummary")}
    >
      {/* Top bar: identity + key metrics */}
      <div className="flex flex-wrap items-center gap-2 px-4 py-3">
        <StatusPill status={run.status} data-run-status="" />
        <span className="inline-flex items-center gap-1 text-sm font-semibold whitespace-nowrap text-foreground">
          <BotIcon className="size-3.5 text-muted-foreground" />
          {agentLabel}
        </span>
        <span className="inline-flex items-center gap-0.5 text-xs whitespace-nowrap text-muted-foreground">
          {providerLabel}
          <span className="text-muted-foreground/50" aria-hidden="true">/</span>
          <span className="text-foreground">{modelLabel}</span>
        </span>
        {reasoningEffortLabel ? (
          <span className="text-xs whitespace-nowrap text-muted-foreground">
            {msg("settings.reasoning", { value0: reasoningEffortLabel })}
          </span>
        ) : null}
        <span className="flex-1" />
        <span className="inline-flex items-center gap-1 text-sm whitespace-nowrap text-muted-foreground tabular-nums">
          <ClockIcon className="size-3.5 opacity-60" />
          <span className="font-semibold text-foreground">{durationLabel}</span>
        </span>
        <Separator orientation="vertical" className="h-5" />
        <span className="inline-flex items-center gap-1 text-sm whitespace-nowrap text-muted-foreground tabular-nums">
          <CircleDollarSignIcon className="size-3.5 opacity-60" />
          <span className="font-semibold text-foreground">{costLabel}</span>
        </span>
      </div>

      {run.fatal_error ? (
        <div className="px-4 pb-3">
          <Alert variant="destructive">
            <TriangleAlertIcon />
            <AlertDescription>{run.fatal_error}</AlertDescription>
          </Alert>
        </div>
      ) : null}

      <Separator />

      {/* Stats grid — all metrics in one uniform row */}
      <div className="grid grid-cols-4 gap-px bg-border sm:grid-cols-7">
        <KpiCell icon={ServerIcon} value={fmt(run.total_api_calls)} label="API" />
        <KpiCell icon={WrenchIcon} value={fmt(run.total_tool_calls)} label={msg("common.tools")} />
        <KpiCell
          icon={TriangleAlertIcon}
          value={fmt(run.error_count)}
          label={msg("common.errors")}
          tone={run.error_count > 0 ? "danger" : undefined}
        />
        <KpiCell value={fmt(run.input_tokens)} label={msg("session.input")} />
        <KpiCell value={fmt(run.output_tokens)} label={msg("common.output")} />
        <KpiCell icon={BrainIcon} value={fmt(run.reasoning_tokens)} label={msg("session.reasoning")} />
        <KpiCell icon={DatabaseIcon} value={fmt(run.cached_input_tokens)} label={msg("session.cached")} />
      </div>

      {/* Timeline footer */}
      {hasTimeline ? (
        <>
          <Separator />
          <div className="flex flex-wrap items-center gap-2 px-4 py-2 text-xs text-muted-foreground tabular-nums">
            {run.started_at ? (
              <span className="inline-flex items-center gap-1">
                <ClockIcon className="size-3" />
                <span className="font-medium">{msg("session.started")}</span>
                <span>{formatFullTimestamp(run.started_at)}</span>
              </span>
            ) : null}
            {run.started_at && run.ended_at ? (
              <ChevronRightIcon className="size-3 opacity-60" aria-hidden="true" />
            ) : null}
            {run.ended_at ? (
              <span className="inline-flex items-center gap-1">
                <span className="font-medium">{msg("session.ended")}</span>
                <span>{formatFullTimestamp(run.ended_at)}</span>
              </span>
            ) : null}
          </div>
        </>
      ) : null}
    </section>
  );
}

function KpiCell({
  icon: Icon,
  value,
  label,
  tone,
}: {
  icon?: React.ComponentType<React.SVGProps<SVGSVGElement>>;
  value: string;
  label: string;
  tone?: "danger";
}) {
  return (
    <div
      data-tone={tone}
      className="group/kpi flex flex-col items-center gap-0.5 bg-card px-2 py-2 text-center"
    >
      <span className="inline-flex items-center gap-1 text-sm font-semibold text-foreground tabular-nums group-data-[tone=danger]/kpi:text-destructive">
        {Icon ? <Icon className="size-3 opacity-60" /> : null}
        {value}
      </span>
      <span className="text-xs text-muted-foreground">{label}</span>
    </div>
  );
}

type RunScope = "workspace" | "global" | undefined;

type TraceUi = {
  scope: RunScope;
  /** Span ids whose children are collapsed. */
  collapsed: ReadonlySet<string>;
  /** Span ids whose payload details are open. */
  detailsOpen: ReadonlySet<string>;
  toggleCollapsed: (spanId: string) => void;
  toggleDetails: (spanId: string) => void;
};

const TraceUiContext = createContext<TraceUi | null>(null);

function useTraceUi(): TraceUi {
  const ui = useContext(TraceUiContext);
  if (!ui) throw new Error("Trace rows must render inside TraceTimeline.");
  return ui;
}

function toggled(ids: ReadonlySet<string>, id: string): Set<string> {
  const next = new Set(ids);
  if (!next.delete(id)) next.add(id);
  return next;
}

function TraceTimeline({ detail, scope }: { detail: RunDetail; scope: RunScope }) {
  const { t: msg } = useTranslation("ui");
  const root = useMemo(() => buildRunTrace(detail, undefined, msg), [detail, msg]);
  // Row state lives here, keyed by span id, so it survives a parent row being
  // collapsed (which unmounts its children) and rows moving while a run is live.
  const [collapsed, setCollapsed] = useState<ReadonlySet<string>>(() => new Set());
  const [detailsOpen, setDetailsOpen] = useState<ReadonlySet<string>>(() => new Set());
  const ui = useMemo<TraceUi>(
    () => ({
      scope,
      collapsed,
      detailsOpen,
      toggleCollapsed: (spanId) => setCollapsed((ids) => toggled(ids, spanId)),
      toggleDetails: (spanId) => setDetailsOpen((ids) => toggled(ids, spanId)),
    }),
    [scope, collapsed, detailsOpen],
  );

  if (root.children.length === 0 && root.status !== "running") {
    return (
      <div className="p-5 text-center text-sm text-muted-foreground">
        {msg("session.noEventsRecordedForThisRun")}
      </div>
    );
  }

  return (
    <TraceUiContext.Provider value={ui}>
      <div className="@container/trace flex min-w-0 flex-col gap-2">
        <h3 className="text-sm font-semibold text-foreground">Trace ({countSpans(root)})</h3>
        <TraceRow span={root} isRoot />
      </div>
    </TraceUiContext.Provider>
  );
}

const SPAN_TYPE_LABEL: Record<TraceSpanType, string> = {
  agent: "Agent",
  get chat() { return msg("common.chat"); },
  get tool() { return msg("session.tool"); },
  get hook() { return msg("session.hook"); },
  get error() { return msg("session.error"); },
  get event() { return msg("session.event"); },
};

const SPAN_TYPE_VARIANT = {
  agent: "trace-agent",
  chat: "trace-chat",
  tool: "trace-tool",
  hook: "trace-event",
  error: "trace-error",
  event: "trace-event",
} as const satisfies Record<TraceSpanType, string>;

function TraceRow({ span, isRoot = false }: { span: TraceSpan; isRoot?: boolean }) {
  const { t: msg } = useTranslation("ui");
  const ui = useTraceUi();
  const childrenOpen = !ui.collapsed.has(span.id);
  const event = span.event;
  const hasChildren = span.children.length > 0;
  const hasDetails = event != null && (event.has_payload || Boolean(event.error_message));
  const showDetails = hasDetails && ui.detailsOpen.has(span.id);

  return (
    <Collapsible open={childrenOpen} onOpenChange={() => ui.toggleCollapsed(span.id)}>
      <div
        data-slot="trace-span"
        data-span-type={span.type}
        data-root={isRoot ? "" : undefined}
        className="min-w-0 overflow-hidden rounded-2xl border border-border/60 bg-card shadow-sm transition-colors duration-200 animate-in fade-in slide-in-from-bottom-1 hover:border-border hover:bg-hover/60 motion-reduce:animate-none data-root:border-trace-bar/60"
      >
        <div className="flex items-center gap-1 pr-4 pl-2">
          {hasChildren ? (
            <CollapsibleTrigger asChild>
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                aria-label={`${childrenOpen ? msg("session.collapse") : msg("session.expand")} ${span.label}`}
              >
                <ChevronRightIcon
                  data-open={childrenOpen ? "true" : "false"}
                  className="transition-transform data-[open=true]:rotate-90"
                  aria-hidden="true"
                />
              </Button>
            </CollapsibleTrigger>
          ) : (
            <span className="size-7 shrink-0" aria-hidden="true" />
          )}
          <button
            type="button"
            className="flex min-h-14 min-w-0 flex-1 items-center gap-3 rounded-md text-left outline-none focus-visible:ring-2 focus-visible:ring-ring/50 enabled:cursor-pointer in-data-root:min-h-16"
            onClick={() => ui.toggleDetails(span.id)}
            aria-expanded={hasDetails ? showDetails : undefined}
            disabled={!hasDetails}
          >
            {event?.tool_name === "todo" && <ToolIcon name="todo" action={event.tool_action} className="size-4 shrink-0" />}
            <TruncatedText className="min-w-0 flex-1 truncate text-sm font-medium text-foreground in-data-root:font-semibold">
              {traceLabel(event, span.label)}
            </TruncatedText>
            {span.status === "failed" ? (
              <StatusPill status="failed" data-span-status="">{msg("shared.fail")}</StatusPill>
            ) : span.status === "running" && !isRoot ? (
              <StatusPill status="running" data-span-status="">{msg("session.runningInline")}</StatusPill>
            ) : null}
            <span className="flex w-16 shrink-0 justify-center">
              <Badge variant={SPAN_TYPE_VARIANT[span.type]}>
                {SPAN_TYPE_LABEL[span.type]}
              </Badge>
            </span>
            <span className="w-20 shrink-0 text-sm whitespace-nowrap text-muted-foreground tabular-nums">
              {span.durationMs != null ? formatSpanDuration(span.durationMs) : ""}
            </span>
            <SpanTokensCell span={span} />
            <span
              data-slot="trace-bar-track"
              className="relative h-2 w-32 shrink-0 @max-lg/trace:hidden @3xl/trace:w-64"
              aria-hidden="true"
            >
              {span.bar ? (
                <span
                  data-slot="trace-bar"
                  className="absolute inset-y-0 left-(--trace-bar-offset) w-(--trace-bar-width) origin-left animate-trace-bar rounded-full bg-trace-bar shadow-sm shadow-trace-bar/60 motion-reduce:animate-none"
                  style={{
                    "--trace-bar-offset": `${(span.bar.offset * 100).toFixed(2)}%`,
                    "--trace-bar-width": `${(span.bar.width * 100).toFixed(2)}%`,
                  } as React.CSSProperties}
                />
              ) : null}
            </span>
          </button>
        </div>

        {showDetails ? <SpanDetails event={event} scope={ui.scope} /> : null}
      </div>

      {hasChildren ? (
        <CollapsibleContent animated>
          <div className="flex min-w-0 flex-col gap-2 pt-2 pl-5 @2xl/trace:pl-8">
            {span.children.map((child) => (
              <TraceRow key={child.id} span={child} />
            ))}
          </div>
        </CollapsibleContent>
      ) : null}
    </Collapsible>
  );
}

function SpanTokensCell({ span }: { span: TraceSpan }) {
  const { t: msg } = useTranslation("ui");
  const tokens = spanTokens(span);
  const title = tokens
    ? [
        msg("session.inputTokens", { value0: tokens.input.toLocaleString(locale()) }),
        msg("session.cachedTokens", { value0: tokens.cached.toLocaleString(locale()) }),
        msg("session.outputTokens", { value0: tokens.output.toLocaleString(locale()) }),
        msg("session.reasoningTokens", { value0: tokens.reasoning.toLocaleString(locale()) }),
      ].join("\n")
    : undefined;
  return (
    <span
      data-slot="trace-tokens"
      className="w-44 shrink-0 truncate pr-2 text-right text-xs whitespace-nowrap text-muted-foreground tabular-nums @max-md/trace:hidden"
      title={title}
      aria-label={tokens ? msg("session.inputOutputTokens", { value0: fmt(tokens.input), value1: fmt(tokens.output) }) : undefined}
    >
      {tokens ? msg("session.inOut", { value0: fmt(tokens.input), value1: fmt(tokens.output) }) : ""}
    </span>
  );
}

export function SpanDetails({ event, scope, inAnalysis = false }: { event: ObservabilityEventSummary; scope: RunScope; inAnalysis?: boolean }) {
  const { t: msg } = useTranslation("ui");
  // Payloads can be large, so they are fetched per event when a row is opened.
  // A recorded event never changes, so it is fetched once.
  const payloadQuery = useQuery({
    queryKey: ["run-event", event.run_session_id, event.step_index, scope],
    queryFn: () => fetchRunEvent(event.run_session_id, event.step_index, scope),
    enabled: event.has_payload,
    staleTime: Infinity,
  });
  const full = payloadQuery.data;
  const summary = (
    <div className="flex flex-wrap gap-x-4 gap-y-1 font-mono text-xs text-muted-foreground">
      {!inAnalysis && <span>{msg("session.step")}{event.step_index}</span>}
      {event.provider ? <span>{msg("session.provider")} {event.provider}</span> : null}
      {event.url ? <span className="break-all">{msg("session.url")} {event.url}</span> : null}
      {event.tool_call_id ? <span>{msg("session.callID")} {event.tool_call_id}</span> : null}
      {!inAnalysis && (
        <>
          {event.prompt_tokens != null ? <span>{msg("session.prompt")} {fmt(event.prompt_tokens)} {msg("session.tok")}</span> : null}
          {event.completion_tokens != null ? <span>{msg("session.completion")} {fmt(event.completion_tokens)} {msg("session.tok")}</span> : null}
          {event.total_tokens != null && event.total_tokens > 0 ? (
            <span>{msg("session.total")} {fmt(event.total_tokens)} {msg("session.tok")}</span>
          ) : null}
        </>
      )}
      <span>{msg("session.time")} {formatFullTimestamp(event.timestamp)}</span>
    </div>
  );

  return (
    <div className="flex min-w-0 flex-col gap-3 border-t border-border p-3">
      {!inAnalysis && (
        <Button asChild size="sm" variant="outline" className="self-start">
          <Link to={runPath(event.run_session_id,scope,undefined,event.step_index)}>{msg("runAnalysis.analyzeStep")} ↗</Link>
        </Button>
      )}
      {inAnalysis && summary}
      {!inAnalysis && event.error_message ? (
        <PayloadSection label={msg("session.error")} value={event.error_message} variant="error" />
      ) : null}
      {payloadQuery.isLoading ? (
        <div className="flex items-center justify-center p-3">
          <LoadingSpinner size="sm" />
        </div>
      ) : payloadQuery.isError ? (
        <div className="text-sm text-destructive">{msg("session.failedToLoadEventDetails")}</div>
      ) : null}
      {full ? (
        <>
          {full.tool_input != null ? <PayloadSection label={msg("session.toolInput")} value={full.tool_input} /> : null}
          {full.tool_output != null ? <PayloadSection label={msg("session.toolOutput")} value={full.tool_output} /> : null}
          {full.request_payload != null ? <PayloadSection label={msg("session.request")} value={full.request_payload} /> : null}
          {full.response_payload != null ? <PayloadSection label={msg("session.response")} value={full.response_payload} /> : null}
          {full.request_config != null ? <PayloadSection label={msg("session.config")} value={full.request_config} /> : null}
          {hasContent(full.metadata) ? <PayloadSection label={msg("session.metadata")} value={full.metadata} /> : null}
        </>
      ) : null}

      {!inAnalysis && summary}
    </div>
  );
}

function hasContent(value: unknown): boolean {
  if (value == null) return false;
  return typeof value !== "object" || Object.keys(value).length > 0;
}

function formatPayload(value: unknown) {
  if (typeof value !== "string") {
    const text = JSON.stringify(value, null, 2);
    return { text, copyText: text, language: "json" };
  }
  if (/^\s*[{[]/.test(value)) {
    try {
      const text = JSON.stringify(JSON.parse(value), null, 2);
      return { text, copyText: value, language: "json" };
    } catch {
      // Tool output can start with a bracket or contain truncated JSON.
    }
  }
  return { text: value, copyText: value, language: undefined };
}

function PayloadSection({
  label,
  value,
  variant,
}: {
  label: string;
  value: unknown;
  variant?: "error";
}) {
  const { t: msg } = useTranslation("ui");
  const { text, copyText, language } = useMemo(() => formatPayload(value), [value]);

  return (
    <div data-variant={variant} className="group/payload flex min-w-0 flex-col gap-1">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium text-muted-foreground">{label}</span>
        <CopyShortcut text={copyText} ariaLabel={msg("session.copy", { value0: label })} />
      </div>
      <div className={`min-w-0 rounded-md border border-border ${language ? jsonStyles.panel : "bg-muted"} group-data-[variant=error]/payload:border-destructive/40 group-data-[variant=error]/payload:bg-destructive/10`}>
        {language ? <RunJson text={text} /> : <CodeBlock value={text} className="max-h-80" />}
      </div>
    </div>
  );
}

function fmt(n: number): string {
  if (n >= 1_000_000) return `${decimal((n / 1_000_000), 1)}M`;
  if (n >= 1_000) return `${decimal((n / 1_000), 1)}k`;
  return String(n);
}

function formatFullTimestamp(iso: string): string {
  try {
    const d = new Date(iso);
    return d.toLocaleString(locale(), {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  } catch {
    return iso;
  }
}
