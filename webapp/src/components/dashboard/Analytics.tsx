import { useTranslation } from "react-i18next";
import type { DashboardStatsPayload, DashboardOverview, ProviderBreakdown, DailyBucket } from "@/types";
import { compactNumber, decimal } from "@/i18n/format";
import { callLabel } from "./callIdentity";
import { CallTable } from "./CallTable";
import { Button } from "../ui/button";
import { BreakdownTable } from "./BreakdownTable";
import {
  calendar,
  duration,
  money,
  palette,
  percent,
  Plot,
  Ranking,
  ratio,
  Spark,
  type Sample,
} from "./AnalyticsCharts";

export const tabs = ["overview", "usage", "models", "tools", "errors", "traces"] as const;
export type Section = (typeof tabs)[number];
export type Target = {
  tab: Section;
  start?: string;
  end?: string;
  model?: string | null;
  provider?: string | null;
  group?: string | null;
  failed?: string | null;
  status?: string | null;
};
type Props = {
  stats: DashboardStatsPayload;
  previous?: DashboardStatsPayload;
  start: string;
  end: string;
  tab: Section;
  go: (target: Target) => void;
};
type Metric = {
  label: string;
  read: (o: DashboardOverview) => number | null;
  format?: (v: number) => string;
  series?: (d: DailyBucket) => number | null | undefined;
  hint?: string;
  tab?: Section;
};

function Metrics({
  items,
  current,
  previous,
  samples,
  go,
}: {
  items: Metric[];
  current: DashboardOverview;
  previous?: DashboardOverview;
  samples?: Sample[];
  go: Props["go"];
}) {
  const { t } = useTranslation("ui");
  return (
    <div className="grid grid-cols-2 gap-3 @3xl:grid-cols-4">
      {items.map(({ label, read, format = compactNumber, series, hint, tab }, i) => {
        const v = read(current),
          old = previous ? read(previous) : null;
        const delta =
          v == null || old == null
            ? null
            : format === percent
              ? v - old
              : old
                ? (100 * (v - old)) / old
                : null;
        const content = (
          <>
            <span className="block truncate text-xs text-muted-foreground">{label}</span>
            <span className="mt-1 flex items-center justify-between gap-2">
              <strong className="text-xl font-semibold tracking-tight @4xl:text-2xl">
                {v == null ? "—" : format(v)}
              </strong>
              {samples && series && (
                <span className="hidden @5xl:block">
                  <Spark
                    values={samples.map((s) =>
                      s.day ? (series(s.day) ?? null) : format === percent || format === duration ? null : 0,
                    )}
                    color={palette[i % 4]}
                  />
                </span>
              )}
            </span>
            {previous && (
              <span className="mt-1 block text-xs text-muted-foreground">
                {delta == null
                  ? "—"
                  : `${delta > 0 ? "+" : ""}${Math.abs(delta) > 999 ? compactNumber(delta) : decimal(delta, 1)}${format === percent ? ` ${t("observability.points")}` : "%"}`}{" "}
              </span>
            )}
          </>
        );
        const style = "min-w-0 rounded-xl bg-card px-4 py-3 text-left ring-1 ring-foreground/10";
        return tab ? (
          <button
            key={label}
            type="button"
            title={hint ?? label}
            onClick={() => go({ tab })}
            className={`${style} cursor-pointer hover:bg-muted/50`}
          >
            {content}
          </button>
        ) : (
          <div key={label} title={hint} className={style}>
            {content}
          </div>
        );
      })}
    </div>
  );
}

function Overview({ stats, previous, go, samples }: Props & { samples: Sample[] }) {
  const { t } = useTranslation("ui");
  const items: Metric[] = [
    { label: t("common.runs"), read: (o) => o.total_runs, series: (d) => d.runs, tab: "traces" },
    {
      label: t("observability.completion"),
      hint: t("observability.completionHint"),
      read: (o) => ratio(o.completed_runs, o.total_runs),
      format: percent,
      series: (d) => ratio(d.completed_runs ?? 0, d.runs),
      tab: "errors",
    },
    {
      label: t("common.estimatedCost"),
      hint: t("observability.costHint"),
      read: (o) => o.total_cost,
      format: money,
      series: (d) => d.cost,
      tab: "usage",
    },
    {
      label: t("common.totalTokens"),
      read: (o) => o.total_input_tokens + o.total_output_tokens,
      series: (d) => d.tokens,
      tab: "usage",
    },
    {
      label: t("observability.p95"),
      hint: t("observability.p95Hint"),
      read: (o) => o.p95_ms,
      format: duration,
      series: (d) => d.p95_ms,
      tab: "traces",
    },
    {
      label: t("observability.api"),
      read: (o) => o.total_api_calls,
      series: (d) => d.api_calls,
      tab: "models",
    },
    {
      label: t("observability.toolCalls"),
      read: (o) => o.total_tool_calls,
      series: (d) => d.tools,
      tab: "tools",
    },
    {
      label: t("observability.cache"),
      hint: t("observability.cacheHint"),
      read: (o) => ratio(o.total_cached_tokens, o.total_input_tokens),
      format: percent,
      series: (d) => ratio(d.cached_tokens, d.input_tokens),
      tab: "usage",
    },
  ];
  return (
    <Metrics items={items} samples={samples} current={stats.overview} previous={previous?.overview} go={go} />
  );
}

export function Analytics(props: Props) {
  const { stats, start, end, tab, go } = props;
  const { t } = useTranslation("ui");
  const samples = calendar(start, end, stats.daily);
  const inspect = (date: string) => go({ tab: "traces", start: date, end: date });
  const model = (row: ProviderBreakdown) => go({ tab: "traces", provider: row.provider, model: row.model });
  const o = stats.overview;
  const plots = { samples, inspect };
  const activity = (
    <Plot
      {...plots}
      title={t("observability.activity")}
      series={[
        { label: t("observability.completed"), color: palette[0], value: (d) => d.completed_runs },
        { label: t("observability.failed"), color: "var(--usage-rose)", value: (d) => d.failed_runs },
        {
          label: t("observability.other"),
          color: palette[3],
          value: (d) => d.runs - (d.completed_runs ?? 0) - (d.failed_runs ?? 0),
        },
      ]}
    />
  );
  const cost = (
    <Plot
      {...plots}
      title={t("observability.spend")}
      format={money}
      series={[{ label: t("observability.currency"), color: palette[1], value: (d) => d.cost }]}
    />
  );
  const latency = (
    <Plot
      {...plots}
      title={t("observability.latency")}
      lines
      format={duration}
      series={[
        { label: t("observability.median"), color: palette[2], value: (d) => d.p50_ms },
        { label: t("observability.tail"), color: palette[1], value: (d) => d.p95_ms },
      ]}
    />
  );
  const apiCalls = { label: t("observability.api"), color: palette[0], value: (d: DailyBucket) => d.api_calls };
  const volume = (
    <Plot
      {...plots}
      title={t("observability.callVolume")}
      series={[
        apiCalls,
        { label: t("observability.toolCalls"), color: palette[2], value: (d) => d.tools },
      ]}
    />
  );
  const spend = (
    <Ranking
      title={t("observability.modelSpend")}
      format={money}
      items={stats.breakdown.map((r) => ({
        name: `${r.provider ?? "—"} / ${r.model ?? "—"}`,
        value: r.total_cost,
        inspect: () => model(r),
      }))}
    />
  );
  const grid = "grid grid-cols-1 gap-4 @3xl:grid-cols-2";
  if (tab === "tools") return <CallTable tab={tab} go={go} calls={stats.calls} />;
  if (tab === "errors")
    return (
      <>
        <Button
          className="self-start"
          variant="outline"
          onClick={() => go({ tab: "traces", status: "failed" })}
        >
          {t("observability.failedRuns")} · {o.failed_runs} →
        </Button>
        <div className={grid}>
          {activity}
          <Plot
            {...plots}
            title={t("common.errors")}
            series={[{ label: t("common.errors"), color: "var(--usage-rose)", value: (d) => d.errors }]}
          />
        </div>
        <CallTable tab={tab} go={go} calls={stats.calls} />
      </>
    );
  if (tab === "models") {
    const models = stats.calls.filter((c) => c.call_group.startsWith("api:"));
    return (
      <>
        <div className="grid grid-cols-1 gap-4 @5xl:grid-cols-3">
          {spend}
          <Plot {...plots} title={t("observability.callVolume")} series={[apiCalls]} />
          <Ranking
            title={t("observability.modelLatency")}
            format={duration}
            items={models.flatMap((c) => c.p95_ms == null ? [] : [{
              name: callLabel(c.call_group),
              value: c.p95_ms,
              inspect: () => go({ tab: "traces", group: c.call_group, failed: null }),
            }])}
          />
        </div>
        <BreakdownTable breakdown={stats.breakdown} inspect={model} />
        <CallTable tab={tab} go={go} calls={models} />
      </>
    );
  }
  if (tab === "usage")
    return (
      <>
        <Metrics
          current={o}
          go={go}
          items={[
            {
              label: t("observability.costRun"),
              read: (r) => (r.total_runs ? r.total_cost / r.total_runs : null),
              format: money,
            },
            {
              label: t("observability.costSession"),
              read: (r) => (r.total_sessions ? r.total_cost / r.total_sessions : null),
              format: money,
            },
            {
              label: t("observability.tokensRun"),
              read: (r) =>
                r.total_runs ? (r.total_input_tokens + r.total_output_tokens) / r.total_runs : null,
            },
            {
              label: t("observability.cache"),
              read: (r) => ratio(r.total_cached_tokens, r.total_input_tokens),
              format: percent,
            },
          ]}
        />
        <div className={grid}>
          {cost}
          {spend}
        </div>
      </>
    );
  return (
    <>
      <Overview {...props} samples={samples} />
      <div className={grid}>
        {activity}
        {cost}
        {latency}
        {volume}
      </div>
      {spend}
    </>
  );
}
