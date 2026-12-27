import { locale } from "@/i18n/format";
import { useTranslation } from "react-i18next";
import { ChartColumnIcon, TableIcon } from "lucide-react";
import { useLayoutEffect, useRef, useState } from "react";
import { cn } from "@/lib/utils";
import type { FormField } from "../../api-types.generated";
import { compactValue } from "./interactionNumbers";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "../ui/table";
import { SeriesKey, VisualAction, VisualHeader } from "./VisualParts";

const SERIES_COLORS = Array.from({ length: 6 }, (_, index) => `var(--series-${index + 1})`);
/** More points than this and markers would hide the line. */
const MAX_MARKERS = 12;

type Point = { label: string; raw: string; value: number };
type Series = { name: string; points: Point[]; color: string };

/** Quiet readout next to the marks. It stays inside the plot at either end. */
function Tip({ at, title, rows }: { at: number; title: string; rows: { series: Series; point: Point }[] }) {
  return (
    <div
      role="tooltip"
      className="pointer-events-none absolute bottom-full left-(--at) z-10 mb-1 flex w-max max-w-full -translate-x-(--at) flex-col gap-1 rounded-md border bg-popover px-3 py-2 text-xs text-popover-foreground shadow-md"
      style={{ "--at": `${at}%` } as React.CSSProperties}
    >
      <span className="truncate text-muted-foreground">{title}</span>
      {rows.map(({ series, point }) => (
        <span key={series.name} className="flex items-center gap-2">
          <SeriesKey color={series.color} shape="line" />
          <strong className="font-semibold tabular-nums" title={point.raw}>{compactValue(point.value, point.raw)}</strong>
          {rows.length > 1 ? <span className="truncate text-muted-foreground">{series.name}</span> : null}
        </span>
      ))}
    </div>
  );
}

function arc(from: number, to: number) {
  // Two pixels of surface separate the slices.
  const gap = 0.7;
  return { strokeDasharray: `${Math.max(0.1, to - from - gap)} 100`, strokeDashoffset: -(from + gap / 2) };
}

function Donut({ points }: { points: Point[] }) {
  const [hovered, setHovered] = useState(-1);
  const [pinned, setPinned] = useState(-1);
  const active = hovered < 0 ? pinned : hovered;
  const total = points.reduce((sum, point) => sum + point.value, 0);
  const shares = points.map((point) => 100 * point.value / total);
  const starts = shares.map((_, index) => shares.slice(0, index).reduce((sum, share) => sum + share, 0));
  const share = (index: number) => `${shares[index].toLocaleString(locale(), { maximumFractionDigits: 1 })}%`;
  const hover = (index: number) => ({
    onPointerEnter: () => setHovered(index),
    onPointerLeave: () => setHovered(-1),
  });
  const toggle = (index: number) => {
    setHovered(-1);
    setPinned(pinned === index ? -1 : index);
  };
  return (
    <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
      <div className="relative size-36 shrink-0">
        <svg className="size-full -rotate-90" viewBox="0 0 120 120" aria-hidden="true">
          {shares.map((value, index) => value > 0 && (
            <circle key={points[index].label} cx="60" cy="60" r="52" fill="none" pathLength="100" {...arc(starts[index], starts[index] + value)}
              stroke={SERIES_COLORS[index]} strokeWidth={active === index ? 14 : 11}
              className={cn("transition-all", active >= 0 && active !== index && "opacity-40")}
              onClick={() => toggle(index)} {...hover(index)} />
          ))}
        </svg>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
          <span className="text-xl font-semibold">{active < 0 ? compactValue(total) : share(active)}</span>
          <span className="max-w-24 truncate text-xs text-muted-foreground">{active < 0 ? "Total" : points[active].label}</span>
        </div>
      </div>
      <ul className="max-w-sm min-w-0 flex-1 basis-44 text-sm">
        {points.map(({ label, raw, value }, index) => (
          <li key={label}>
            <button type="button" aria-pressed={pinned === index}
              className="flex h-8 w-full min-w-0 cursor-pointer items-center gap-2 rounded-md px-2 text-left outline-none hover:bg-hover focus-visible:ring-2 focus-visible:ring-ring aria-pressed:bg-muted"
              onClick={() => toggle(index)} onFocus={() => setHovered(index)} onBlur={() => setHovered(-1)} {...hover(index)}>
              <SeriesKey color={SERIES_COLORS[index]} />
              <span className="min-w-0 flex-1 truncate">{label}</span>
              <span className="shrink-0 font-medium tabular-nums" title={raw}>{compactValue(value, raw)}</span>
              <span className="w-12 shrink-0 text-right text-xs text-muted-foreground tabular-nums">{share(index)}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

/**
 * Labels centered under or over their category. When they get tight, every
 * second, third... one shows, at an even rhythm. Hidden labels stay
 * measurable, so they return as the plot grows.
 */
function PlotLabels({ children }: { children: React.ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const track = ref.current!;
    const labels = Array.from(track.querySelectorAll("span"));
    function layout() {
      const width = track.clientWidth;
      const slot = width / labels.length;
      const sizes = labels.map((label) => label.offsetWidth);
      const stride = Math.max(1, Math.ceil((Math.max(...sizes) + 4) / slot));
      const last = labels.length - 1;
      labels.forEach((label, index) => {
        const left = Math.max(0, Math.min(width - sizes[index], slot * (index + 0.5) - sizes[index] / 2));
        // The last category always shows, so its neighbor may have to give way.
        const shown = index === last || (index % stride === 0 && last - index >= stride);
        label.style.setProperty("--label-x", `${left}px`);
        label.style.visibility = shown ? "visible" : "hidden";
      });
    }
    layout();
    const observer = new ResizeObserver(layout);
    observer.observe(track);
    labels.forEach((label) => observer.observe(label));
    return () => observer.disconnect();
  }, [children]);
  return <div ref={ref} aria-hidden="true" className="pointer-events-none absolute inset-0 text-xs [&>span]:left-(--label-x)">{children}</div>;
}

function plotScale(series: Series[], line: boolean) {
  const values = series.flatMap(({ points }) => points.map((point) => point.value));
  // Fit the axis to the data range so small variations stay visible; flat series keep zero.
  const min = Math.min(...values);
  const max = Math.max(...values);
  // Bars need room past the range so the shortest one stays visible, without crossing zero.
  const pad = line ? 0 : (max - min) / 10;
  const low = min === max ? Math.min(0, min) : min > 0 ? Math.max(0, min - pad) : min;
  const high = min === max ? Math.max(0, max) || (low === 0 ? 1 : 0) : max < 0 ? Math.min(0, max + pad) : max;
  const base = Math.min(high, Math.max(low, 0));
  // Bars carry their value past their end, so they need more air above and below.
  const inset = line ? 5 : 11;
  const span = 100 - 2 * inset;
  const top = (value: number) => inset + span * (high - value) / (high - low);
  const crossesZero = low < 0 && high > 0;
  return {
    base, top, floor: top(low),
    height: (value: number) => span * Math.abs(value - base) / (high - low),
    // Zero replaces the middle line, which would only crowd it.
    lines: [top(high), crossesZero ? top(0) : 50, top(low)],
    zero: low <= 0 && high >= 0 ? top(0) : null,
    ticks: crossesZero ? [high, 0, low] : [high, low],
  };
}

type Scale = ReturnType<typeof plotScale>;

function Bars({ series, index, scale }: { series: Series[]; index: number; scale: Scale }) {
  return (
    <span className="absolute inset-0 flex justify-center gap-0.5 px-1">
      {series.map(({ name, points, color }) => {
        const { value } = points[index];
        return (
          <span key={name} className="relative h-full w-6 min-w-0 shrink">
            <span
              data-bar={name}
              className={cn(
                "absolute inset-x-0 top-(--bar-top) h-(--bar-height) bg-(--bar-color)",
                value < scale.base ? "rounded-b-sm" : "rounded-t-sm",
              )}
              style={{
                "--bar-top": `${scale.top(Math.max(value, scale.base))}%`,
                "--bar-height": `${scale.height(value)}%`,
                "--bar-color": color,
              } as React.CSSProperties}
            />
          </span>
        );
      })}
    </span>
  );
}

function Lines({ series, active, scale }: { series: Series[]; active: number; scale: Scale }) {
  const count = series[0].points.length;
  const x = (index: number) => 100 * (index + 0.5) / count;
  const { floor } = scale;
  return (
    <>
      {active >= 0 ? <line data-crosshair="" x1={`${x(active)}%`} x2={`${x(active)}%`} y1="0" y2="100%" stroke="var(--muted-foreground)" /> : null}
      {series.length === 1 ? (
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" width="100%" height="100%">
          <polygon
            fill={series[0].color} opacity="0.1"
            points={[
              `${x(0)},${floor}`,
              ...series[0].points.map(({ value }, index) => `${x(index)},${scale.top(value)}`),
              `${x(count - 1)},${floor}`,
            ].join(" ")}
          />
        </svg>
      ) : null}
      {series.map(({ name, points, color }) => (
        <g key={name} fill={color} stroke={color}>
          {points.slice(1).map(({ value }, index) => (
            <line key={index} strokeWidth="2" strokeLinecap="round"
              x1={`${x(index)}%`} y1={`${scale.top(points[index].value)}%`} x2={`${x(index + 1)}%`} y2={`${scale.top(value)}%`} />
          ))}
          {points.map(({ value }, index) => (
            // The ring in the surface color keeps markers apart from lines they cross.
            <circle key={index} cx={`${x(index)}%`} cy={`${scale.top(value)}%`} stroke="var(--chart-surface)" strokeWidth="2"
              r={index === active ? 6 : count > MAX_MARKERS ? 0 : 4.5} />
          ))}
        </g>
      ))}
    </>
  );
}

function BarValues({ points, scale }: { points: Point[]; scale: Scale }) {
  return (
    <PlotLabels>
      {points.map(({ label, value, raw }) => (
        <span key={label}
          className={cn("absolute top-(--bar-end) w-max max-w-full truncate px-1 tabular-nums", value < scale.base ? "mt-0.5" : "-mt-0.5 -translate-y-full")}
          style={{ "--bar-end": `${scale.top(value)}%` } as React.CSSProperties}>
          {compactValue(value, raw)}
        </span>
      ))}
    </PlotLabels>
  );
}

function Cartesian({ series, line }: { series: Series[]; line: boolean }) {
  const [active, inspect] = useState(-1);
  const scale = plotScale(series, line);
  const { points } = series[0];
  const single = series.length === 1;
  return (
    <div className="flex flex-col gap-2">
      {single ? null : (
        <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
          {series.map(({ name, color }) => (
            <span key={name} className="flex items-center gap-1.5"><SeriesKey color={color} shape={line ? "line" : "square"} />{name}</span>
          ))}
        </div>
      )}
      <div className="flex gap-2">
        <div aria-hidden="true" className="h-44 shrink-0 text-right text-xs text-muted-foreground tabular-nums">
          {scale.ticks.map((tick) => (
            <span key={tick} className="relative top-(--tick) block h-0" style={{ "--tick": `${scale.top(tick)}%` } as React.CSSProperties}>
              <span className="block -translate-y-1/2">{compactValue(+tick.toPrecision(6))}</span>
            </span>
          ))}
        </div>
        <div className="min-w-0 flex-1">
          <div className="relative h-44">
            <svg className="absolute inset-0 size-full overflow-visible" aria-hidden="true">
              {scale.lines.map((y, index) => <line key={index} x2="100%" y1={`${y}%`} y2={`${y}%`} stroke="var(--border)" opacity="0.6" />)}
              {scale.zero !== null && (
                <line data-zero="" x2="100%" y1={`${scale.zero}%`} y2={`${scale.zero}%`} stroke="var(--muted-foreground)" opacity="0.6" />
              )}
              {line ? <Lines series={series} active={active} scale={scale} /> : null}
            </svg>
            <div className="absolute inset-0 flex" onPointerLeave={() => inspect(-1)}>
              {points.map(({ label, raw }, index) => (
                <button type="button" key={label}
                  className={cn("relative min-w-0 flex-1 rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring", !line && active === index && "bg-muted/60")}
                  aria-label={`${label}: ${single ? raw : series.map((item) => `${item.name} ${item.points[index].raw}`).join(", ")}`}
                  onPointerEnter={() => inspect(index)} onFocus={() => inspect(index)} onBlur={() => inspect(-1)} onClick={() => inspect(index)}>
                  {line ? null : <Bars series={series} index={index} scale={scale} />}
                </button>
              ))}
            </div>
            {!line && single ? <BarValues points={points} scale={scale} /> : null}
            {active >= 0 ? (
              <Tip at={100 * (active + 0.5) / points.length} title={points[active].label}
                rows={series.map((item) => ({ series: item, point: item.points[active] }))} />
            ) : null}
          </div>
          <div className="relative h-5 text-muted-foreground">
            <PlotLabels>
              {points.map(({ label }) => <span key={label} className="absolute top-1 w-max max-w-full truncate">{label}</span>)}
            </PlotLabels>
          </div>
        </div>
      </div>
    </div>
  );
}

export function InteractionChart({ field }: { field: FormField }) {
  const { t: msg } = useTranslation("ui");
  const [table, setTable] = useState(false);
  const series = (field.options ?? [msg("session.value")]).map((name, column): Series => ({
    name,
    color: SERIES_COLORS[column],
    points: (field.rows ?? []).map(row => ({ label: row[0], raw: row[column + 1], value: Number(row[column + 1]) })),
  }));
  const { points } = series[0];
  if (!points.length) return null;
  return (
    <figure className="flex min-w-0 flex-col gap-2" aria-label={msg("session.chart", { value0: field.label, value1: field.kind })}>
      <VisualHeader as="figcaption" label={field.label}>
        <VisualAction icon={table ? ChartColumnIcon : TableIcon} label={table ? msg("session.showChart") : msg("session.showData")} onClick={() => setTable(!table)} />
      </VisualHeader>
      {table ? (
        <Table aria-label={field.label}>
          <TableHeader><TableRow><TableHead>{msg("session.label")}</TableHead>{series.map(s => (
            <TableHead key={s.name}><div className="text-right">{s.name}</div></TableHead>
          ))}</TableRow></TableHeader>
          <TableBody>{points.map(({ label }, i) => (
            <TableRow key={label}><TableCell>{label}</TableCell>{series.map(s => (
              <TableCell key={s.name}><div className="text-right tabular-nums">{s.points[i].raw}</div></TableCell>
            ))}</TableRow>
          ))}</TableBody>
        </Table>
      ) : field.kind === "donut" ? <Donut points={points} /> : <Cartesian series={series} line={field.kind === "line"} />}
    </figure>
  );
}
