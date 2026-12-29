import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { ArrowLeftIcon, ArrowUpRightIcon, BotIcon, ActivityIcon } from "lucide-react";
import { ToolIcon } from "../session/toolIcons";
import { compactNumber, locale, usd } from "@/i18n/format";
import type { RunDetail } from "@/types";
import { cn } from "@/lib/utils";
import { Button } from "../ui/button";
import { Card, CardHeader, CardTitle, CardContent } from "../ui/card";
import { Input } from "../ui/input";
import { Collapsible, CollapsibleTrigger, CollapsibleContent } from "../ui/collapsible";
import { StatusPill } from "../shared/StatusPill";
import { PageHeader } from "../shared/PageHeader";
import { LoadingSpinner } from "../shared/LoadingSpinner";
import { CopyShortcut } from "../shared/CopyShortcut";
import { SpanDetails, useRunDetail } from "../session/RunDetailModal";
import { runPath } from "../session/runActivity";
import { buildRunTrace, formatSpanDuration } from "../session/runTrace";
import { money, percent } from "./AnalyticsCharts";
import { RunHighlights } from "./RunHighlights";
import { hasEvent, isCall, repeats, tokenSplit, stepTitle, type Step } from "./runSteps";

type Scope = "global" | "workspace";
type Selection = { steps: Step[]; selected?: Step; select: (step: Step) => void };

function RunHeader({ detail, steps }: { detail: RunDetail; steps: Step[] }) {
  const { t } = useTranslation("ui");
  const { run } = detail;
  const calls = steps.filter(isCall);
  const failed = calls.filter((s) => s.status === "failed");
  const metrics = [
    [
      t("dashboard.duration"),
      run.total_duration_ms == null ? "—" : formatSpanDuration(run.total_duration_ms),
    ],
    [t("common.estimatedCost"), money(run.estimated_cost_usd)],
    [
      t("observability.cache"),
      run.input_tokens
        ? percent((100 * Math.min(run.input_tokens, Math.max(0, run.cached_input_tokens))) / run.input_tokens)
        : "—",
    ],
    [t("runAnalysis.failedCalls"), calls.length ? `${failed.length} / ${calls.length}` : "—"],
  ];
  return (
    <div className="flex flex-wrap items-center justify-between gap-5">
      <div className="min-w-0 flex-1 basis-72">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="truncate text-xl font-semibold">
            {detail.session_title || run.agent_name || t("runAnalysis.title")}
          </h1>
          <StatusPill status={run.status} />
        </div>
        <p className="mt-1 text-sm text-muted-foreground">
          {[new Date(run.started_at).toLocaleString(locale()), run.provider, run.model, run.agent_type]
            .filter(Boolean)
            .join(" · ")}
        </p>
        <div className="flex items-center gap-1 text-xs text-muted-foreground">
          <span className="truncate font-mono">{run.run_session_id}</span>
          <CopyShortcut variant="ghost" size="icon-xs" text={run.run_session_id} />
        </div>
      </div>
      <dl className="grid grid-cols-2 gap-4 @lg:grid-cols-4">
        {metrics.map(([label, value]) => (
          <div key={label}>
            <dt className="text-xs text-muted-foreground">{label}</dt>
            <dd className="text-lg font-semibold">{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function stepCost(step: Step) {
  const cost = step.event.estimated_cost_usd;
  if (cost == null) return "—";
  return usd(cost, cost > 0 && cost < 0.0001 ? 6 : 4);
}

function StepRow({ step, active, onSelect }: { step: Step; active: boolean; onSelect: () => void }) {
  const { t } = useTranslation("ui");
  const ref = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (active) ref.current?.scrollIntoView?.({ block: "nearest" });
  }, [active]);
  const Icon = step.type === "chat" ? BotIcon : ActivityIcon;
  const failed = step.status === "failed";
  const title = stepTitle(step);
  return (
    <button
      ref={ref}
      type="button"
      aria-pressed={active}
      onClick={onSelect}
      className="flex w-full cursor-pointer items-center gap-2 rounded-md px-2 py-2 text-left text-sm hover:bg-muted aria-pressed:bg-usage-blue/15"
    >
      <span className="w-9 shrink-0 text-right text-xs text-muted-foreground">#{step.event.step_index}</span>
      {step.type === "tool" ? (
        <ToolIcon name={step.event.tool_name ?? ""} action={step.event.tool_action} className="size-4 shrink-0 text-muted-foreground" />
      ) : (
        <Icon className={cn("size-4 shrink-0", step.type === "chat" ? "text-usage-blue" : "text-muted-foreground")} />
      )}
      <span className="min-w-0 flex-1">
        <span className="block truncate" title={title}>
          {title}
        </span>
        {step.type === "tool" && (
          <span className="block truncate font-mono text-xs text-muted-foreground">{step.label}</span>
        )}
      </span>
      {step.event.repeat_of != null && (
        <span className="hidden text-xs text-muted-foreground @4xl:block">{t("runAnalysis.repeat")}</span>
      )}
      {failed && <span className="text-xs text-destructive">{t("runAnalysis.failure")}</span>}
      {step.status === "running" && <StatusPill status="running" />}
      {step.type === "chat" && (
        <span className="shrink-0 text-xs tabular-nums text-muted-foreground" title={t("common.estimatedCost")}>
          <span className="sr-only">{t("common.estimatedCost")} </span>
          {stepCost(step)}
        </span>
      )}
      <span className="w-16 shrink-0 text-right text-xs text-muted-foreground">
        {step.durationMs == null ? "—" : formatSpanDuration(step.durationMs)}
      </span>
      <span className="relative hidden h-2 w-1/4 overflow-hidden rounded-sm bg-muted @2xl:block">
        {step.bar && (
          <span
            className={cn(
              "absolute inset-y-0 left-(--offset) w-(--width) min-w-0.5 rounded-sm",
              failed ? "bg-usage-rose" : step.type === "chat" ? "bg-usage-blue" : "bg-usage-cyan",
            )}
            style={
              {
                "--offset": `${step.bar.offset * 100}%`,
                "--width": `${step.bar.width * 100}%`,
              } as CSSProperties
            }
          />
        )}
      </span>
    </button>
  );
}

function Inspector({ steps, selected, select, scope }: { scope: Scope } & Selection) {
  const { t } = useTranslation("ui");
  const header = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const node = header.current;
    if (node && node.getBoundingClientRect().top > window.innerHeight * 0.65)
      node.scrollIntoView?.({ block: "center" });
  }, [selected?.event.step_index]);
  if (!selected)
    return (
      <Card className="@4xl:col-span-2">
        <CardHeader>
          <CardTitle>{t("runAnalysis.inspector")}</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-muted-foreground">{t("runAnalysis.choose")}</p>
        </CardContent>
      </Card>
    );
  const event = selected.event;
  const same = repeats(steps, selected);
  const tokens = tokenSplit(selected);
  const href = new URL(window.location.href);
  href.searchParams.set("step", String(event.step_index));
  return (
    <Card key={event.step_index} className="min-w-0 @4xl:col-span-2">
      <CardHeader>
        <div ref={header} className="flex items-center justify-between">
          <span className="text-xs text-muted-foreground">
            {t("runAnalysis.step", { number: event.step_index })} · {selected.label}
          </span>
          <CopyShortcut text={href.href} ariaLabel={t("runAnalysis.copy")} size="icon-xs" />
        </div>
        <CardTitle>
          <span className="wrap-anywhere">{stepTitle(selected)}</span>
        </CardTitle>
        {selected.type === "tool" && (
          <span className="text-xs text-muted-foreground">
            {event.tool_intent ? t("runAnalysis.intent") : t("runAnalysis.inferred")}
          </span>
        )}
      </CardHeader>
      <CardContent>
        <div className="grid min-w-0 grid-cols-1 gap-3">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <StatusPill
              status={selected.status === "ok" ? "completed" : (selected.status ?? event.event_type)}
            />
            {selected.durationMs != null && <span>{formatSpanDuration(selected.durationMs)}</span>}
            {event.status_code != null && <span>{event.status_code}</span>}
            {event.total_tokens != null && (
              <span>
                {compactNumber(event.total_tokens)} {t("dashboard.tokens")}
              </span>
            )}
          </div>
          {selected.type === "chat" && (
            <dl className="grid gap-1 text-xs">
              <div className="flex justify-between gap-2">
                <dt className="text-muted-foreground">{t("common.estimatedCost")}</dt>
                <dd>{stepCost(selected)}</dd>
              </div>
              {[
                [t("dashboard.inTokens"), event.prompt_tokens],
                [t("runAnalysis.cache"), tokens.cached],
                [t("runAnalysis.fresh"), tokens.fresh],
                [t("dashboard.outTokens"), event.completion_tokens],
              ].map(([label, value]) => (
                <div key={label} className="flex justify-between gap-2">
                  <dt className="text-muted-foreground">{label}</dt>
                  <dd>{value?.toLocaleString(locale()) ?? "—"}</dd>
                </div>
              ))}
            </dl>
          )}
          {event.error_message && (
            <p className="max-h-32 overflow-auto wrap-anywhere text-destructive">{event.error_message}</p>
          )}
          {same.length > 1 && (
            <div>
              <p className="mb-1 text-xs text-muted-foreground">{t("runAnalysis.repeated")}</p>
              <div className="flex flex-wrap gap-1">
                {same.map((s) => (
                  <Button
                    size="sm"
                    variant={s === selected ? "secondary" : "outline"}
                    key={s.id}
                    onClick={() => select(s)}
                  >
                    #{s.event.step_index}
                  </Button>
                ))}
              </div>
            </div>
          )}
          {selected.children.map((child) => (
            <Button asChild key={child.id} variant="outline" size="sm">
              <Link to={runPath(child.id, scope)}>
                {t("runAnalysis.child")}
                <ArrowUpRightIcon />
              </Link>
            </Button>
          ))}
          <Collapsible className="min-w-0">
            <CollapsibleTrigger asChild>
              <Button variant="outline" size="sm">
                {selected.type === "chat" ? t("runAnalysis.request") : t("runAnalysis.raw")}
              </Button>
            </CollapsibleTrigger>
            <CollapsibleContent>
              <SpanDetails event={event} scope={scope} inAnalysis />
            </CollapsibleContent>
          </Collapsible>
        </div>
      </CardContent>
    </Card>
  );
}

function Investigation({ detail, scope }: { detail: RunDetail; scope: Scope }) {
  const { t } = useTranslation("ui");
  const [params, setParams] = useSearchParams();
  const [failedOnly, setFailedOnly] = useState(false);
  const [search, setSearch] = useState("");
  const root = useMemo(() => buildRunTrace(detail, undefined, t), [detail, t]);
  const steps = root.children.filter(hasEvent);
  const failures = steps.filter((s) => s.status === "failed");
  const visible = steps.filter(
    (s) =>
      (!failedOnly || s.status === "failed") &&
      `${stepTitle(s)} ${s.label}`.toLowerCase().includes(search.trim().toLowerCase()),
  );
  const selected = visible.find((s) => String(s.event.step_index) === params.get("step"));
  function select(step: Step) {
    if (!visible.includes(step)) {
      setSearch("");
      if (step.status !== "failed") setFailedOnly(false);
    }
    const next = new URLSearchParams(params);
    next.set("step", String(step.event.step_index));
    setParams(next, { replace: true });
  }
  const nextFailure =
    failures.find((s) => s.event.step_index > (selected?.event.step_index ?? -1)) ?? failures[0];
  return (
    <div className="mx-auto flex w-full max-w-screen-2xl flex-col gap-4 tabular-nums">
      <RunHeader detail={detail} steps={steps} />
      {detail.run.fatal_error && (
        <p role="alert" className="wrap-anywhere text-destructive">
          {detail.run.fatal_error}
        </p>
      )}
      {root.children
        .flatMap((s) => (s.event ? [] : s.run ? [s] : s.children))
        .map((child) => (
          <Link className="text-sm underline" key={child.id} to={runPath(child.id, scope)}>
            {t("runAnalysis.child")} · {child.label}
          </Link>
        ))}
      {steps.length ? (
        <>
          <RunHighlights steps={steps} select={select} />
          <div className="grid min-w-0 grid-cols-1 items-start gap-4 @4xl:grid-cols-5">
            <Card className="min-w-0 @4xl:col-span-3">
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <CardTitle>
                    {t("runAnalysis.steps")} · {visible.length}
                  </CardTitle>
                  <div className="flex flex-wrap gap-2">
                    <Input
                      type="search"
                      className="max-w-44"
                      placeholder={t("runAnalysis.search")}
                      aria-label={t("runAnalysis.search")}
                      value={search}
                      onChange={(e) => setSearch(e.target.value)}
                    />
                    <Button
                      size="sm"
                      variant={failedOnly ? "secondary" : "outline"}
                      aria-pressed={failedOnly}
                      onClick={() => setFailedOnly(!failedOnly)}
                    >
                      {t("runAnalysis.failOnly")}
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={!nextFailure}
                      onClick={() => select(nextFailure)}
                    >
                      {t("runAnalysis.next")}
                    </Button>
                  </div>
                </div>
              </CardHeader>
              <CardContent>
                <div className="max-h-96 overflow-auto @4xl:max-h-144">
                  {visible.map((step) => (
                    <StepRow
                      key={step.event.step_index}
                      step={step}
                      active={selected === step}
                      onSelect={() => select(step)}
                    />
                  ))}
                  {!visible.length && <p>{t("runAnalysis.noMatch")}</p>}
                </div>
              </CardContent>
            </Card>
            <Inspector steps={steps} selected={selected} select={select} scope={scope} />
          </div>
        </>
      ) : (
        <p className="text-muted-foreground">{t("runAnalysis.empty")}</p>
      )}
    </div>
  );
}

export default function RunAnalysisPage() {
  const { runId = "" } = useParams();
  const [params] = useSearchParams();
  const { t } = useTranslation("ui");
  const scope = params.get("scope") === "global" ? "global" : "workspace";
  const detail = useRunDetail(runId, scope);
  const run = detail.data?.run;
  const isTurn = run?.agent_type === "session_turn" || run?.agent_type === "single_turn";
  const back = new URLSearchParams(params);
  back.delete("step");
  back.set("tab", "traces");
  return (
    <section className="flex min-h-0 min-w-0 flex-1 flex-col">
      <PageHeader title={t("runAnalysis.title")}>
        {detail.data?.can_open_session && run?.session_id && (
          <Button asChild variant="outline" size="sm">
            <Link to={{
              pathname: `/sessions/${encodeURIComponent(run.session_id)}`,
              search: isTurn ? `?run=${encodeURIComponent(run.run_session_id)}` : "",
            }}>
              {isTurn ? t("runAnalysis.viewInChat") : t("common.openSession")}
              <ArrowUpRightIcon />
            </Link>
          </Button>
        )}
      </PageHeader>
      <div className="@container min-h-0 flex-1 overflow-y-auto px-4 pb-6 sm:px-6">
        <div className="mx-auto flex max-w-screen-2xl flex-wrap items-center gap-3 py-3 text-xs text-muted-foreground">
          <Link className="inline-flex items-center gap-1 hover:underline" to={`/dashboard?${back}`}>
            <ArrowLeftIcon className="size-3" />
            {t("runAnalysis.back")}
          </Link>
          {run?.parent_run_session_id && (
            <Link className="underline" to={runPath(run.parent_run_session_id, scope)}>
              {t("runAnalysis.parent")}
            </Link>
          )}
        </div>
        {detail.isLoading && <LoadingSpinner size="md" />}
        {detail.isError && (
          <p role="alert" className="text-destructive">
            {t("session.failedToLoadRunDetails")}
          </p>
        )}
        {detail.data && <Investigation key={runId} detail={detail.data} scope={scope} />}
      </div>
    </section>
  );
}
