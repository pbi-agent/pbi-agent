import { type CSSProperties, useState } from "react";
import type { DailyBucket, DashboardStatsPayload } from "../../types";
import { Card, CardContent, CardHeader, CardTitle } from "../ui/card";
import { Tooltip, TooltipTrigger, TooltipContent } from "../ui/tooltip";
import { ToggleGroup, ToggleGroupItem } from "../ui/toggle-group";

import { DAY, usageSeries, type Segment } from "./usageSeries";
import { ActivityCards } from "./ActivityCards";
const percent = (value: number, total: number) =>
  total
    ? `${((100 * value) / total).toLocaleString(undefined, { maximumFractionDigits: 1 })}%`
    : "0%";
const compact = new Intl.NumberFormat(undefined, {
  notation: "compact",
  maximumFractionDigits: 1,
});
const date = new Intl.DateTimeFormat(undefined, {
  month: "short",
  day: "numeric",
  timeZone: "UTC",
});
const money = (value: number) =>
  `$${value.toFixed(value > 0 && value < 1 ? 4 : 2)}`;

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
}: ReturnType<typeof usageSeries> & ChartControls) {
  const [selected, setSelected] = useState<number | null>(null);
  const peak = Math.max(...bars.map((bar) => bar[mode]));
  const unit = Math.max(1, 10 ** Math.floor(Math.log10(peak / 4)));
  const ceiling = Math.ceil(peak / (4 * unit)) * 4 * unit;
  const active =
    selected ??
    (mode === "cumulative"
      ? bars.length - 1
      : bars.findIndex((bar) => bar[mode] === peak));
  const point = bars[active];
  const formatter =
    bars[bars.length - 1].to - bars[0].from >= 365 * DAY
      ? new Intl.DateTimeFormat(undefined, {
          month: "short",
          day: "numeric",
          year: "numeric",
          timeZone: "UTC",
        })
      : date;
  const label = (bar: typeof point) =>
    bar.from === bar.to
      ? formatter.format(bar.from)
      : formatter.formatRange(bar.from, bar.to);
  const interval = step === 1 ? "Daily" : `${step}-day totals`;

  return (
    <Card>
      <CardHeader className="flex flex-wrap items-center justify-between">
        <CardTitle>Tokens over time</CardTitle>
        <div className="flex flex-wrap gap-2">
          <ToggleGroup
            type="single"
            size="sm"
            variant="outline"
            value={byType ? "type" : "model"}
            aria-label="Stack by"
            onValueChange={(value) => {
              if (value) setByType(value === "type");
            }}
          >
            <ToggleGroupItem value="model">Model</ToggleGroupItem>
            <ToggleGroupItem value="type">Token type</ToggleGroupItem>
          </ToggleGroup>
          <ToggleGroup
            type="single"
            size="sm"
            variant="outline"
            value={mode}
            aria-label="Chart mode"
            onValueChange={(value) => {
              if (value === "tokens" || value === "cumulative") setMode(value);
            }}
          >
            <ToggleGroupItem value="tokens">{interval}</ToggleGroupItem>
            <ToggleGroupItem value="cumulative">Cumulative</ToggleGroupItem>
          </ToggleGroup>
        </div>
      </CardHeader>
      <CardContent>
        <div className="relative mt-3 mb-8 ml-12 h-52 @2xl:h-64">
          {[0, 1, 2, 3, 4].map((tick) => (
            <div
              key={tick}
              className="absolute inset-x-0 bottom-(--tick) border-t border-dashed"
              style={{ "--tick": `${tick * 25}%` } as CSSProperties}
            >
              <span className="absolute right-full -translate-y-1/2 pr-2 text-xs text-muted-foreground">
                {compact.format((ceiling * tick) / 4)}
              </span>
            </div>
          ))}
          <div
            className="absolute inset-0 flex"
            onPointerLeave={() => setSelected(null)}
          >
            {bars.map((bar, i) => (
              <Tooltip key={bar.from} disableHoverableContent>
                <TooltipTrigger asChild>
                  <button
                    type="button"
                    className="flex min-w-0 flex-1 items-end justify-center rounded-sm focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                    aria-label={`${label(bar)}: ${bar[mode].toLocaleString()} tokens, ${bar.runs} runs, ${money(bar.cost)}; ${segments.map((seg, j) => `${seg.name}: ${bar.parts[j].toLocaleString()} (${percent(bar.parts[j], bar[mode])})`).join(", ")}`}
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
                    onClick={() => setSelected(i)}
                    onFocus={() => setSelected(i)}
                    onBlur={() => setSelected(null)}
                  >
                    <span
                      className={`h-(--bar-height) w-2/3 max-w-16 ${bar[mode] ? "min-h-0.5" : ""} flex flex-col-reverse overflow-hidden rounded-t-sm ${i === active ? "ring-2 ring-foreground/30 ring-offset-1 ring-offset-card" : "opacity-80"}`}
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
                <TooltipContent sideOffset={6}>
                  <div className="flex max-h-(--radix-tooltip-content-available-height) min-w-0 flex-col gap-2 overflow-y-auto text-left tabular-nums">
                    <div className="flex flex-wrap justify-between gap-x-4">
                      <span>{label(bar)} UTC</span>
                      <strong>
                        {bar[mode].toLocaleString()}{" "}
                        {mode === "cumulative" ? "cumulative tokens" : "tokens"}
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
                                <span>{bar.parts[j].toLocaleString()}</span>
                                <span className="w-12 shrink-0 text-right text-muted-foreground">
                                  {percent(bar.parts[j], bar[mode])}
                                </span>
                              </div>
                            ),
                        )}
                      </div>
                    )}
                    <div className="border-t pt-1 text-muted-foreground">
                      {mode === "cumulative" &&
                        `This period: ${bar.tokens.toLocaleString()} tokens · `}
                      {bar.runs.toLocaleString()}{" "}
                      {bar.runs === 1 ? "run" : "runs"} · {money(bar.cost)}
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
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t pt-3 text-muted-foreground tabular-nums">
          <span className="flex items-center gap-2">{label(point)}</span>
          <strong className="text-foreground">
            {point.tokens.toLocaleString()} tokens
          </strong>
          <span>{point.runs} runs</span>
          <span>{money(point.cost)}</span>
          {mode === "cumulative" && (
            <span>{point.cumulative.toLocaleString()} cumulative</span>
          )}
        </div>
        <div
          className="mt-3 flex flex-wrap gap-x-5 gap-y-2 text-xs"
          aria-label="Stack breakdown"
        >
          {segments.map((seg, j) => (
            <span key={j} className="flex min-w-0 items-center gap-1.5">
              <span
                className="size-2.5 shrink-0 rounded-sm bg-(--segment)"
                style={{ "--segment": seg.color } as CSSProperties}
              />
              <span className="truncate" title={seg.name}>
                {seg.name}
              </span>
              <span className="text-muted-foreground">
                {compact.format(point.parts[j])} ·{" "}
                {percent(point.parts[j], point[mode])}
              </span>
            </span>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}

function Distribution({
  title,
  note,
  items,
  total,
}: {
  title: string;
  note?: string;
  items: Segment[];
  total: number;
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
      </CardHeader>
      <CardContent>
        <div className="space-y-3">
          {items.map(({ name, color, tokens }, index) => (
            <div key={index}>
              <div className="mb-1 flex items-center gap-2">
                <span className="truncate" title={name}>
                  {name}
                </span>
                <span className="ml-auto">{tokens.toLocaleString()}</span>
                <span className="w-14 shrink-0 text-right text-xs text-muted-foreground">
                  {percent(tokens, total)}
                </span>
              </div>
              <div className="h-1.5 overflow-hidden rounded-full bg-muted">
                <div
                  className="h-full w-(--share) rounded-full bg-(--segment)"
                  style={
                    {
                      "--segment": color,
                      "--share": `${(100 * tokens) / total}%`,
                    } as CSSProperties
                  }
                />
              </div>
            </div>
          ))}
        </div>
        {note && <p className="mt-3 text-xs text-muted-foreground">{note}</p>}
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
  const data = usageSeries(
    daily,
    models,
    start,
    end,
    byType,
    mode === "cumulative",
  );
  const total = o.total_input_tokens + o.total_output_tokens;
  const peak = daily.reduce<DailyBucket | undefined>(
    (best, row) => (!best || row.tokens > best.tokens ? row : best),
    undefined,
  );
  const summaries = [
    ["Total tokens", compact.format(total)],
    ["Daily average", compact.format(total / data.days)],
    [
      "Peak day",
      peak?.tokens
        ? `${compact.format(peak.tokens)} · ${date.format(Date.parse(peak.date))}`
        : "—",
    ],
    ["Estimated cost", money(o.total_cost)],
  ];
  return (
    <div className="flex flex-col gap-5 tabular-nums">
      <dl className="grid grid-cols-2 gap-4 @2xl:grid-cols-4">
        {summaries.map(([name, value]) => (
          <div key={name}>
            <dt className="text-muted-foreground">{name}</dt>
            <dd className="mt-1 text-xl font-semibold tracking-tight @3xl:text-2xl">
              {value}
            </dd>
          </div>
        ))}
      </dl>
      {total && peak?.tokens ? (
        <>
          <UsageChart
            key={`${start}:${end}`}
            {...data}
            {...{ mode, setMode, byType, setByType }}
          />
          <div className="grid gap-5 @2xl:grid-cols-2">
            <Distribution
              note={`Input: ${o.total_input_tokens.toLocaleString()} including cache · Reasoning: ${o.total_reasoning_tokens.toLocaleString()} in output`}
              title="Token mix"
              items={data.types}
              total={total}
            />
            <Distribution
              title="Top models by tokens"
              items={data.modelSegments.slice(0, 5)}
              total={total}
            />
          </div>
        </>
      ) : (
        <Card>
          <CardContent>
            <p className="py-12 text-center text-muted-foreground">
              No token usage matches these filters. Try another date range or
              scope.
            </p>
          </CardContent>
        </Card>
      )}
      <ActivityCards overview={o} />
    </div>
  );
}
