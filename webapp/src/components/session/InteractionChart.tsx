import { useState } from "react";
import type { FormField } from "../../api-types.generated";
import { compactValue } from "./interactionNumbers";
import { Button } from "../ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "../ui/table";

const colors = ["blue", "amber", "emerald", "violet", "rose", "cyan"].map((name) => `var(--usage-${name})`);

type Point = { label: string; raw: string; value: number };
type PlotProps = { points: Point[]; active: number; inspect: (index: number) => void };

function Donut({ points, active, inspect, pinned, toggle }: PlotProps & { pinned: number; toggle: (index: number) => void }) {
  const total = points.reduce((sum, point) => sum + point.value, 0);
  const shares = points.map((point) => 100 * point.value / total);
  return (
    <div className="flex flex-wrap items-center justify-center gap-4">
      <svg className="size-40 max-w-full" viewBox="0 0 120 120" aria-hidden="true">
        {shares.map((share, i) => share > 0 && (
          <circle key={points[i].label} cx="60" cy="60" r="47" fill="none" pathLength="100"
            transform="rotate(-90 60 60)" stroke={colors[i]} strokeWidth={active === i ? 20 : 15}
            strokeDasharray={`${share} ${100 - share}`}
            strokeDashoffset={-shares.slice(0, i).reduce((sum, part) => sum + part, 0)}
            onPointerEnter={() => inspect(i)} onPointerLeave={() => inspect(-1)} onClick={() => toggle(i)} />
        ))}
        <text x="60" y="65" textAnchor="middle" fill="currentColor" fontSize="14">
          {active < 0 ? compactValue(total) : `${Number(shares[active].toFixed(1))}%`}
        </text>
      </svg>
      <div className="grid min-w-0 flex-1 basis-44 gap-1">
        {points.map(({ label, raw, value }, i) => (
          <Button key={label} type="button" size="sm" className="min-w-0 justify-start" variant={active === i ? "secondary" : "ghost"}
            aria-pressed={pinned === i} onClick={() => toggle(i)}
            onFocus={() => inspect(i)} onBlur={() => inspect(-1)}
            onPointerEnter={() => inspect(i)} onPointerLeave={() => inspect(-1)}>
            <svg aria-hidden="true" viewBox="0 0 12 12" className="size-3"><circle cx="6" cy="6" r="6" fill={colors[i]} /></svg>
            <span className="min-w-0 truncate">{label}</span>
            <span className="ml-2 max-w-1/2 shrink-0 truncate" title={raw}>{compactValue(value, raw)}</span>
          </Button>
        ))}
      </div>
    </div>
  );
}

function Cartesian({ points, active, inspect, line }: PlotProps & { line: boolean }) {
  const values = points.map((point) => point.value);
  const low = Math.min(0, ...values);
  const high = Math.max(0, ...values) || (low === 0 ? 1 : 0);
  const step = 100 / points.length;
  const x = (i: number) => `${step * (i + 0.5)}%`;
  const y = (value: number) => `${5 + 90 * (high - value) / (high - low)}%`;
  return (
    <div className="flex gap-2">
      <div className="flex h-40 shrink-0 flex-col justify-between text-xs text-muted-foreground">
        <span>{compactValue(high)}</span><span>{compactValue(low)}</span>
      </div>
      <div className="min-w-0 flex-1">
        <div className={line ? "relative mx-1.5" : "relative"}>
          <svg className="h-40 w-full overflow-visible" aria-hidden="true">
            {["5%", "50%", "95%"].map((tick) => <line key={tick} x2="100%" y1={tick} y2={tick} stroke="var(--border)" />)}
            <line x2="100%" y1={y(0)} y2={y(0)} stroke="var(--muted-foreground)" />
            {line && values.slice(1).map((v, i) => (
              <line key={i} x1={x(i)} y1={y(values[i])} x2={x(i + 1)} y2={y(v)}
                stroke={colors[0]} strokeWidth="2" strokeLinecap="round" />
            ))}
            {values.map((v, i) => line
              ? <circle key={i} cx={x(i)} cy={y(v)} r={i === active ? 6 : 3} fill={colors[0]} />
              : <rect key={i} x={`${step * (i + 0.18)}%`} width={`${step * 0.64}%`} rx="2"
                  y={y(Math.max(v, 0))} height={`${90 * Math.abs(v) / (high - low)}%`}
                  fill={colors[0]} opacity={i === active ? 1 : 0.65} />)}
          </svg>
          <div className="absolute inset-0 flex">
            {points.map(({ label, raw }, i) => (
              <button type="button" key={label} className="min-w-0 flex-1 focus-visible:ring-2 focus-visible:ring-ring"
                aria-label={`${label}: ${raw}`} aria-pressed={active === i}
                onPointerEnter={() => inspect(i)} onFocus={() => inspect(i)} onClick={() => inspect(i)} />
            ))}
          </div>
        </div>
        <div className="flex min-w-0 justify-between gap-2 text-xs text-muted-foreground">
          <span className="truncate">{points[0].label}</span><span className="truncate">{points.at(-1)?.label}</span>
        </div>
      </div>
    </div>
  );
}

export function InteractionChart({ field }: { field: FormField }) {
  const [table, setTable] = useState(false);
  const [index, inspect] = useState(field.kind === "donut" ? -1 : 0);
  const [pinned, setPinned] = useState(-1);
  function toggle(i: number) {
    inspect(-1);
    setPinned(pinned === i ? -1 : i);
  }
  const points = (field.rows ?? []).map(([label, raw]) => ({ label, raw, value: Number(raw) }));
  const active = Math.min(index < 0 ? pinned : index, points.length - 1);
  if (!points.length) return null;
  const point = points[active];
  const plot = { points, active, inspect };
  return (
    <figure className="min-w-0 space-y-3" aria-label={`${field.label} ${field.kind} chart`}>
      <figcaption className="flex flex-wrap items-center justify-between gap-2">
        <strong>{field.label}</strong>
        <Button type="button" size="sm" variant="outline" onClick={() => setTable(!table)}>
          {table ? "Show chart" : "Show data"}
        </Button>
      </figcaption>
      {table ? (
        <Table aria-label={field.label}>
          <TableHeader><TableRow><TableHead>Label</TableHead><TableHead>Value</TableHead></TableRow></TableHeader>
          <TableBody>{points.map(({ label, raw }) => (
            <TableRow key={label}><TableCell>{label}</TableCell><TableCell>{raw}</TableCell></TableRow>
          ))}</TableBody>
        </Table>
      ) : (
        <>
          <p aria-live="polite">
            {point ? <>{point.label}: <strong title={point.raw}>{compactValue(point.value, point.raw)}</strong></> : "All categories"}
          </p>
          {field.kind === "donut" ? <Donut {...plot} pinned={pinned} toggle={toggle} /> : <Cartesian {...plot} line={field.kind === "line"} />}
        </>
      )}
    </figure>
  );
}
