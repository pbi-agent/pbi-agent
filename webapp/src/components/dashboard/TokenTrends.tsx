import { useTranslation } from "react-i18next";
import { compactNumber, countLabel, locale, usd } from "@/i18n/format";
import { type CSSProperties, useState } from "react";
import type { DashboardStatsPayload } from "../../types";
import { cn } from "@/lib/utils";
import { Card, CardContent, CardHeader, CardTitle } from "../ui/card";
import { Tooltip, TooltipTrigger, TooltipContent } from "../ui/tooltip";
import { ToggleGroup, ToggleGroupItem } from "../ui/toggle-group";

import { DAY, usageSeries } from "./usageSeries";
const percent = (value: number, total: number) =>
  total
    ? `${((100 * value) / total).toLocaleString(locale(), { maximumFractionDigits: 1 })}%`
    : "0%";
const chartDate = () => new Intl.DateTimeFormat(locale(), {
  month: "short",
  day: "numeric",
  timeZone: "UTC",
});
const money = (value: number) =>
  usd(value, value > 0 && value < 1 ? 4 : 2);

type ChartControls = {
  mode: "tokens" | "cumulative";
  setMode: (mode: "tokens" | "cumulative") => void;
  byType: boolean;
  setByType: (value: boolean) => void;
};
function UsageChart({
  bars,
  step,
  segments,
  mode,
  setMode,
  byType,
  setByType,
  reasoningTokens,
}: ReturnType<typeof usageSeries> & ChartControls & { reasoningTokens: number }) {
  const { t: msg } = useTranslation("ui");
  const date = chartDate();
  const [selected, setSelected] = useState<number | null>(null);
  const peak = Math.max(...bars.map((bar) => bar[mode]));
  const unit = Math.max(1, 10 ** Math.floor(Math.log10(peak / 4)));
  const ceiling = Math.ceil(peak / (4 * unit)) * 4 * unit;
  const active =
    selected ??
    (mode === "cumulative"
      ? bars.length - 1
      : bars.findIndex((bar) => bar[mode] === peak));
  const total = segments.reduce((sum, seg) => sum + seg.tokens, 0);
  const formatter =
    bars[bars.length - 1].to - bars[0].from >= 365 * DAY
      ? new Intl.DateTimeFormat(locale(), {
          month: "short",
          day: "numeric",
          year: "numeric",
          timeZone: "UTC",
        })
      : date;
  const label = (bar: (typeof bars)[number]) =>
    bar.from === bar.to
      ? formatter.format(bar.from)
      : formatter.formatRange(bar.from, bar.to);
  const interval = step === 1 ? msg("dashboard.daily") : msg("dashboard.dayTotals", { value0: step });

  return (
    <Card>
      <CardHeader className="flex flex-wrap items-center justify-between">
        <CardTitle>{msg("dashboard.tokensOverTime")}</CardTitle>
        <div className="flex flex-wrap gap-2">
          <ToggleGroup
            type="single"
            size="sm"
            variant="outline"
            value={byType ? "type" : "model"}
            aria-label={msg("dashboard.stackBy")}
            onValueChange={(value) => {
              if (value) setByType(value === "type");
            }}
          >
            <ToggleGroupItem value="model">{msg("common.model")}</ToggleGroupItem>
            <ToggleGroupItem value="type">{msg("dashboard.tokenType")}</ToggleGroupItem>
          </ToggleGroup>
          <ToggleGroup
            type="single"
            size="sm"
            variant="outline"
            value={mode}
            aria-label={msg("dashboard.chartMode")}
            onValueChange={(value) => {
              if (value === "tokens" || value === "cumulative") setMode(value);
            }}
          >
            <ToggleGroupItem value="tokens">{interval}</ToggleGroupItem>
            <ToggleGroupItem value="cumulative">{msg("dashboard.cumulative")}</ToggleGroupItem>
          </ToggleGroup>
        </div>
      </CardHeader>
      <CardContent>
        <div className="relative mt-3 mb-10 ml-12 h-52 @2xl:h-64">
          {[0, 1, 2, 3, 4].map((tick) => (
            <div
              key={tick}
              className="absolute inset-x-0 bottom-(--tick) border-t border-dashed"
              style={{ "--tick": `${tick * 25}%` } as CSSProperties}
            >
              <span className="absolute right-full -translate-y-1/2 pr-2 text-xs text-muted-foreground">
                {compactNumber((ceiling * tick) / 4)}
              </span>
            </div>
          ))}
          <div
            className="absolute inset-0 flex"
            onPointerLeave={() => setSelected(null)}
          >
            {bars.map((bar, i) => (
              <Tooltip key={bar.from} disableHoverableContent open={i === selected}>
                <TooltipTrigger asChild>
                  <button
                    type="button"
                    className="flex min-w-0 flex-1 items-end justify-center rounded-sm focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                    aria-label={msg("dashboard.tokensRuns", { value0: label(bar), value1: bar[mode].toLocaleString(locale()), value2: bar.runs, value3: money(bar.cost), value4: segments.map((seg, j) => `${seg.name}: ${bar.parts[j].toLocaleString(locale())} (${percent(bar.parts[j], bar[mode])})`).join(", ") })}
                    tabIndex={i === active ? 0 : -1}
                    onKeyDown={(event) => {
                      if (event.key === "ArrowLeft")
                        (
                          event.currentTarget
                            .previousElementSibling as HTMLElement | null
                        )?.focus();
                      if (event.key === "ArrowRight")
                        (
                          event.currentTarget
                            .nextElementSibling as HTMLElement | null
                        )?.focus();
                    }}
                    onPointerEnter={() => setSelected(i)}
                    onClick={() => setSelected(i)} // Tap shows the tooltip on touch screens.
                    onFocus={() => setSelected(i)}
                    onBlur={() => setSelected(null)}
                  >
                    <span
                      className={`h-(--bar-height) w-2/3 max-w-16 ${bar[mode] ? "min-h-0.5" : ""} flex flex-col-reverse overflow-hidden rounded-t-sm ${i === selected ? "ring-2 ring-foreground/30 ring-offset-1 ring-offset-card" : ""}`}
                      style={
                        {
                          "--bar-height": `${(100 * bar[mode]) / ceiling}%`,
                        } as CSSProperties
                      }
                    >
                      {segments.map((seg, j) =>
                        bar.parts[j] > 0 ? (
                          <span
                            key={j}
                            className="grow-(--weight) bg-(--segment)"
                            style={
                              {
                                "--segment": seg.color,
                                "--weight": bar.parts[j],
                              } as CSSProperties
                            }
                          />
                        ) : null,
                      )}
                    </span>
                  </button>
                </TooltipTrigger>
                <TooltipContent sideOffset={6} onEscapeKeyDown={() => setSelected(null)}>
                  <div className="flex max-h-(--radix-tooltip-content-available-height) min-w-0 flex-col gap-2 overflow-y-auto text-left tabular-nums">
                    <div className="flex flex-wrap justify-between gap-x-4">
                      <span>{label(bar)} UTC</span>
                      <strong>
                        {bar[mode].toLocaleString(locale())}{" "}
                        {mode === "cumulative" ? msg("dashboard.cumulativeTokens") : msg("shared.tokens")}
                      </strong>
                    </div>
                    {bar[mode] > 0 && (
                      <div className="space-y-1">
                        {segments.map(
                          (seg, j) =>
                            bar.parts[j] > 0 && (
                              <div className="flex items-center gap-2" key={j}>
                                <span
                                  className="size-2 shrink-0 rounded-sm bg-(--segment)"
                                  style={
                                    { "--segment": seg.color } as CSSProperties
                                  }
                                />
                                <span className="mr-auto wrap-anywhere">
                                  {seg.name}
                                </span>
                                <span>{bar.parts[j].toLocaleString(locale())}</span>
                                <span className="w-12 shrink-0 text-right text-muted-foreground">
                                  {percent(bar.parts[j], bar[mode])}
                                </span>
                              </div>
                            ),
                        )}
                      </div>
                    )}
                    <div className="flex flex-wrap justify-between gap-x-4 border-t pt-1 text-muted-foreground">
                      {mode === "cumulative" && (
                        <span>{msg("dashboard.thisPeriod")} {bar.tokens.toLocaleString(locale())} {msg("shared.tokens")}</span>
                      )}
                      <span>
                        {countLabel(bar.runs, "run")}
                      </span>
                      <span>{money(bar.cost)}</span>
                    </div>
                  </div>
                </TooltipContent>
              </Tooltip>
            ))}
          </div>
          <div className="absolute inset-x-0 top-full flex justify-between pt-2 text-xs text-muted-foreground">
            <span>{date.format(bars[0].from)}</span>
            {bars.length > 6 &&
              [1, 2, 3].map((q) => (
                <span
                  key={q}
                  className="absolute left-(--label) hidden -translate-x-1/2 @lg:inline"
                  style={
                    {
                      "--label": `${(100 * (Math.floor((bars.length * q) / 4) + 0.5)) / bars.length}%`,
                    } as CSSProperties
                  }
                >
                  {date.format(bars[Math.floor((bars.length * q) / 4)].from)}
                </span>
              ))}
            {bars.length > 1 && (
              <span>{date.format(bars[bars.length - 1].to)}</span>
            )}
          </div>
        </div>
        <ul
          className="flex flex-wrap gap-x-6 gap-y-2 text-sm"
          aria-label={byType ? msg("dashboard.tokensByType") : msg("dashboard.tokensByModel")}
        >
          {segments.map((seg) => (
            <li key={seg.name} className="flex min-w-0 items-center gap-2">
              <span
                aria-hidden="true"
                className="size-2.5 shrink-0 rounded-sm bg-(--segment)"
                style={{ "--segment": seg.color } as CSSProperties}
              />
              <span className="truncate" title={seg.name}>
                {seg.name}
              </span>
              <span>{compactNumber(seg.tokens)}</span>
              <span className="text-muted-foreground">
                {percent(seg.tokens, total)}
              </span>
            </li>
          ))}
        </ul>
        {byType && reasoningTokens > 0 && (
          <p className="mt-3 text-xs text-muted-foreground">
            {msg("dashboard.outputIncludes")} {reasoningTokens.toLocaleString(locale())} {msg("dashboard.reasoningTokens")}
          </p>
        )}
      </CardContent>
    </Card>
  );
}

type Props = ChartControls & {
  models: string[];
  stats: DashboardStatsPayload;
  start: string;
  end: string;
};

export function TokenTrends({
  stats: { overview: o, daily },
  models,
  mode,
  setMode,
  byType,
  setByType,
  start,
  end,
}: Props) {
  const { t: msg } = useTranslation("ui");
  const data = usageSeries(
    daily,
    models,
    start,
    end,
    byType,
    mode === "cumulative",
  );
  const total = o.total_input_tokens + o.total_output_tokens;
  const summaries = [
    { key: "common.totalTokens" as const, value: compactNumber(total) },
    { key: "common.estimatedCost" as const, value: money(o.total_cost) },
    { key: "common.runs" as const, value: o.total_runs.toLocaleString(locale()) },
    { key: "common.errors" as const, value: o.total_errors.toLocaleString(locale()), alert: o.total_errors > 0 },
  ];
  return (
    <div className="flex flex-col gap-5 tabular-nums">
      <dl className="grid grid-cols-2 gap-4 @2xl:grid-cols-4">
        {summaries.map(({ key, value, alert }) => (
          <div key={key}>
            <dt className="text-muted-foreground">{msg(key)}</dt>
            <dd className={cn("mt-1 text-xl font-semibold tracking-tight @3xl:text-2xl", alert && "text-destructive")}>
              {value}
            </dd>
          </div>
        ))}
      </dl>
      {total && daily.some((day) => day.tokens > 0) ? (
        <UsageChart
          key={`${start}:${end}`}
          {...data}
          {...{ mode, setMode, byType, setByType }}
          reasoningTokens={o.total_reasoning_tokens}
        />
      ) : (
        <Card>
          <CardContent>
            <p className="py-12 text-center text-muted-foreground">
              {msg("dashboard.noTokenUsageMatchesTheseFiltersTry")}
            </p>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
