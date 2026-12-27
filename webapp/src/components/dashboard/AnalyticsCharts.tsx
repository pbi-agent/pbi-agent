import type { CSSProperties } from "react";
import { useTranslation } from "react-i18next";
import type { DailyBucket } from "@/types";
import { compactNumber, decimal, locale, usd } from "@/i18n/format";
import { Card, CardHeader, CardTitle, CardContent } from "../ui/card";
import { Tooltip, TooltipTrigger, TooltipContent } from "../ui/tooltip";
import { DAY } from "./usageSeries";

export const money = (v: number) => usd(v, v > 0 && v < 1 ? 4 : 2);
export const duration = (v: number) =>
  v < 1000
    ? `${Math.round(v)}ms`
    : v < 60000
      ? `${decimal(v / 1000, 1)}s`
      : v < 3600000
        ? `${decimal(v / 60000, 1)}m`
        : `${decimal(v / 3600000, 1)}h`;
export const percent = (v: number) => `${decimal(v, 1)}%`;
export const ratio = (a: number, b: number) => (b ? (100 * a) / b : null);
export const palette = [
  "var(--usage-blue)",
  "var(--usage-violet)",
  "var(--usage-cyan)",
  "var(--usage-amber)",
];
export type Sample = { date: string; day?: DailyBucket };
export function calendar(start: string, end: string, daily: DailyBucket[]): Sample[] {
  const first = Date.parse(start),
    count = (Date.parse(end) - first) / DAY + 1;
  if (count > 120) return daily.map((day) => ({ date: day.date, day }));
  const lookup = new Map(daily.map((day) => [day.date, day]));
  return Array.from({ length: count }, (_, i) => {
    const date = new Date(first + i * DAY).toISOString().slice(0, 10);
    return { date, day: lookup.get(date) };
  });
}

type Series = { label: string; color: string; value: (day: DailyBucket) => number | null | undefined };
type PlotProps = {
  title: string;
  samples: Sample[];
  series: Series[];
  inspect: (date: string) => void;
  format?: (v: number) => string;
  lines?: boolean;
};

function path(values: (number | null)[], max: number) {
  return values
    .map((v, i) =>
      v == null
        ? ""
        : `${values[i - 1] == null ? "M" : "L"}${((i + 0.5) * 100) / values.length},${100 - (v * 100) / max}`,
    )
    .join(" ");
}
export function Spark({ values, color }: { values: (number | null)[]; color: string }) {
  const max = Math.max(1, ...values.map((v) => v ?? 0));
  return (
    <svg aria-hidden="true" viewBox="0 0 100 100" preserveAspectRatio="none" className="h-7 w-20 shrink-0">
      <path
        d={path(values, max)}
        stroke={color}
        fill="none"
        strokeWidth={1.6}
        vectorEffect="non-scaling-stroke"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function Plot({ title, samples, series, inspect, format = compactNumber, lines = false }: PlotProps) {
  const { t } = useTranslation("ui");
  const rows = samples.map(({ date, day }) => ({
    date,
    values: series.map((s) => (day ? (s.value(day) ?? null) : lines ? null : 0)),
  }));
  const peak = Math.max(
    0,
    ...rows.map(({ values }) =>
      lines ? Math.max(...values.map((v) => v ?? 0)) : values.reduce<number>((n, v) => n + (v ?? 0), 0),
    ),
  );
  const top = peak ? Number((peak * 1.08).toPrecision(2)) : 1;
  const label = new Intl.DateTimeFormat(locale(), { month: "short", day: "numeric", timeZone: "UTC" });
  const ticks = Array.from(new Set([0, Math.floor(rows.length / 2), rows.length - 1]));
  return (
    <Card className="min-w-0">
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        <div className="flex flex-wrap gap-x-4 text-xs text-muted-foreground">
          {series.map((s) => (
            <span key={s.label} className="inline-flex items-center gap-1.5">
              <span
                className="size-2 rounded-full bg-(--tone)"
                style={{ "--tone": s.color } as CSSProperties}
              />
              {s.label}
            </span>
          ))}
        </div>
      </CardHeader>
      <CardContent>
        {!rows.length || (lines && !rows.some((r) => r.values.some((v) => v != null))) ? (
          <p className="py-16 text-center text-muted-foreground">{t("dashboard.noRunDataAvailable")}</p>
        ) : (
          <div className="relative ml-14 mt-3 mb-6 h-36 text-xs text-muted-foreground">
            {[0, 0.5, 1].map((f) => (
              <div
                key={f}
                className="absolute inset-x-0 border-t border-dashed bottom-(--level)"
                style={{ "--level": `${f * 100}%` } as CSSProperties}
              >
                <span className="absolute right-full -translate-y-1/2 pr-2">{format(top * f)}</span>
              </div>
            ))}
            {lines && (
              <svg
                aria-hidden="true"
                className="absolute inset-0 size-full"
                viewBox="0 0 100 100"
                preserveAspectRatio="none"
              >
                {series.map(({ color, label }, i) => (
                  <path
                    key={label}
                    d={path(
                      rows.map((r) => r.values[i]),
                      top,
                    )}
                    stroke={color}
                    strokeWidth={2}
                    vectorEffect="non-scaling-stroke"
                    fill="none"
                    strokeLinejoin="round"
                  />
                ))}
              </svg>
            )}
            <div className="absolute inset-0 flex">
              {rows.map(({ date, values }) => {
                const details = series.map(
                  ({ label }, i) => `${label}: ${values[i] == null ? "—" : format(values[i])}`,
                );
                return (
                  <Tooltip key={date}>
                    <TooltipTrigger asChild>
                      <button
                        type="button"
                        className="relative flex min-w-0 flex-1 cursor-pointer flex-col-reverse items-center hover:bg-muted/40 focus-visible:outline-ring disabled:cursor-default"
                        aria-label={`${date} · ${details.join(", ")}`}
                        onClick={() => inspect(date)}
                      >
                        {values.map((v, i) =>
                          v == null ? null : lines ? (
                            <span
                              key={i}
                              className="absolute size-1.5 translate-y-1/2 rounded-full bg-(--tone) bottom-(--level)"
                              style={
                                {
                                  "--tone": series[i].color,
                                  "--level": `${(100 * v) / top}%`,
                                } as CSSProperties
                              }
                            />
                          ) : (
                            <span
                              key={i}
                              className="w-4/5 max-w-10 bg-(--tone) h-(--level) first:rounded-b-xs last:rounded-t-xs"
                              style={
                                {
                                  "--tone": series[i].color,
                                  "--level": `${(100 * v) / top}%`,
                                } as CSSProperties
                              }
                            />
                          ),
                        )}
                      </button>
                    </TooltipTrigger>
                    <TooltipContent>
                      <div className="grid gap-1">
                        <strong>{date}</strong>
                        {details.map((s) => (
                          <div key={s}>{s}</div>
                        ))}
                        <div>{t("observability.inspect")} →</div>
                      </div>
                    </TooltipContent>
                  </Tooltip>
                );
              })}
            </div>
            <div className="absolute inset-x-0 top-full flex justify-between pt-2">
              {ticks.map((i) => (
                <span key={i}>{label.format(Date.parse(rows[i].date))}</span>
              ))}
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

type Rank = { name: string; value: number; inspect: () => void };
export function Ranking({
  title,
  items,
  format = compactNumber,
}: {
  title: string;
  items: Rank[];
  format?: (v: number) => string;
}) {
  const { t } = useTranslation("ui");
  const sorted = [...items].sort((a, b) => b.value - a.value).slice(0, 8);
  return (
    <Card className="min-w-0">
      <CardHeader>
        <CardTitle>{title}</CardTitle>
      </CardHeader>
      <CardContent>
        <div className="grid gap-2">
          {!sorted.length && <p className="text-muted-foreground">{t("dashboard.noRunDataAvailable")}</p>}
          {sorted.map(({ name, value, inspect }, i) => (
            <button
              type="button"
              key={name}
              onClick={inspect}
              className="grid cursor-pointer gap-y-1 rounded text-left text-xs hover:bg-muted"
            >
              <span className="flex min-w-0 justify-between gap-4">
                <span className="truncate" title={name}>
                  {name}
                </span>
                <span>{format(value)}</span>
              </span>
              <span className="h-1.5 rounded-full bg-muted">
                <span
                  className="block h-full rounded-full bg-(--tone) w-(--level)"
                  style={
                    {
                      "--level": `${(100 * value) / (sorted[0].value || 1)}%`,
                      "--tone": palette[i % palette.length],
                    } as CSSProperties
                  }
                />
              </span>
            </button>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}
