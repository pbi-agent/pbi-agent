import {
  MessagesSquare,
  Play,
  Radio,
  Wrench,
  TriangleAlert,
  Timer,
} from "lucide-react";
import type { DashboardOverview } from "../../types";
import { Card, CardContent } from "../ui/card";

export function ActivityCards({
  overview: o,
}: {
  overview: DashboardOverview;
}) {
  const ratio = (n: number, d: number) =>
    d ? (n / d).toLocaleString(undefined, { maximumFractionDigits: 1 }) : "—";
  const perRun = (n: number) => `${ratio(n, o.total_runs)} per run`;
  const cards = [
    {
      name: "Sessions",
      icon: MessagesSquare,
      color: "text-usage-blue",
      value: o.total_sessions,
      detail: `${ratio(o.total_runs, o.total_sessions)} runs per session`,
    },
    {
      name: "Runs",
      icon: Play,
      color: "text-usage-emerald",
      value: o.total_runs,
      detail: `${o.completed_runs.toLocaleString()} completed`,
    },
    {
      name: "API calls",
      icon: Radio,
      color: "text-usage-violet",
      value: o.total_api_calls,
      detail: perRun(o.total_api_calls),
    },
    {
      name: "Tool calls",
      icon: Wrench,
      color: "text-usage-amber",
      value: o.total_tool_calls,
      detail: perRun(o.total_tool_calls),
    },
    {
      name: "Errors",
      icon: TriangleAlert,
      color: "text-usage-rose",
      value: o.total_errors,
      detail: `${o.failed_runs.toLocaleString()} failed runs`,
    },
    {
      name: "Avg duration",
      icon: Timer,
      color: "text-usage-cyan",
      value:
        o.avg_duration_ms == null
          ? "—"
          : o.avg_duration_ms < 1000
            ? `${Math.round(o.avg_duration_ms)}ms`
            : `${ratio(o.avg_duration_ms, 1000)}s`,
      detail: "Per timed run",
    },
  ];
  return (
    <section
      aria-label="Run activity"
      className="grid grid-cols-2 gap-3 @lg:grid-cols-3 @5xl:grid-cols-6"
    >
      {cards.map(({ name, icon: Icon, color, value, detail }) => (
        <Card size="sm" key={name}>
          <CardContent>
            <div className="flex items-center gap-2 text-muted-foreground">
              <Icon aria-hidden size={16} className={color} />
              {name}
            </div>
            <div className="my-1 text-xl font-semibold">
              {value.toLocaleString()}
            </div>
            <div className="text-xs text-muted-foreground">{detail}</div>
          </CardContent>
        </Card>
      ))}
    </section>
  );
}
