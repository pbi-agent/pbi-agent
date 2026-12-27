import { useTranslation } from "react-i18next";
import { BoxesIcon, WrenchIcon } from "lucide-react";
import type { DashboardStatsPayload } from "@/types";
import { locale } from "@/i18n/format";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "../ui/card";
import { Button } from "../ui/button";
import { Table, TableHeader, TableBody, TableHead, TableCell, TableRow } from "../ui/table";
import type { Section, Target } from "./Analytics";
import { duration, percent, Ranking } from "./AnalyticsCharts";
import { callLabel, modelIdentity, toolPurpose } from "./callIdentity";

type Rows = DashboardStatsPayload["calls"];
type Props = { calls: Rows; tab: Section; go: (target: Target) => void };
type GroupProps = { rows: Rows; tools: boolean; errors: boolean; inspect: (group: string) => void };

function CallGroup({ rows, tools, errors, inspect }: GroupProps) {
  const { t } = useTranslation("ui");
  const title = tools ? t("observability.toolExecutions") : t("observability.modelCalls");
  const Icon = tools ? WrenchIcon : BoxesIcon;
  const calls = rows.reduce((n, r) => n + r.calls, 0);
  const time = rows.reduce((n, r) => n + (r.duration_ms ?? 0), 0);
  const summary = t("observability.callSummary", {
    count: calls,
    countText: calls.toLocaleString(locale()),
    time: rows.some((r) => r.duration_ms != null) ? duration(time) : "—",
  });
  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle>
            <span className="flex items-center gap-2">
              <Icon className="size-4 text-muted-foreground" />
              {title}
            </span>
          </CardTitle>
          <span className="text-xs text-muted-foreground">{summary}</span>
        </div>
        {!errors && (
          <CardDescription>
            {tools ? t("observability.toolHint") : t("observability.modelHint")}
          </CardDescription>
        )}
      </CardHeader>
      <CardContent>
        <Table aria-label={title}>
          <TableHeader>
            <TableRow>
              <TableHead>{tools ? t("observability.tool") : t("common.model")}</TableHead>
              <TableHead>{tools ? t("observability.purpose") : t("common.provider")}</TableHead>
              {(["calls", "failures", "failureRate"] as const).map((key) => (
                <TableHead key={key}>
                  <div className="text-right">{t(`observability.${key}`)}</div>
                </TableHead>
              ))}
              {(errors
                ? [t("observability.affected"), t("observability.lastFailure")]
                : [t("dashboard.avgDuration"), t("observability.tail"), t("observability.totalTime")]
              ).map((label) => (
                <TableHead key={label}>
                  <div className="text-right">{label}</div>
                </TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((c) => {
              const identity = tools ? null : modelIdentity(c.call_group);
              const name = identity?.model ?? callLabel(c.call_group);
              return (
                <TableRow key={c.call_group}>
                  <TableCell>
                    <Button
                      variant="link"
                      size="sm"
                      title={t("observability.inspect")}
                      aria-label={callLabel(c.call_group)}
                      onClick={() => inspect(c.call_group)}
                    >
                      {name}
                    </Button>
                  </TableCell>
                  <TableCell>
                    <span className="text-muted-foreground">{identity?.provider ?? toolPurpose(name)}</span>
                  </TableCell>
                  <TableCell>
                    <div className="text-right">{c.calls.toLocaleString(locale())}</div>
                  </TableCell>
                  <TableCell>
                    <div
                      className={
                        c.failures ? "text-right text-destructive" : "text-right text-muted-foreground"
                      }
                    >
                      {c.failures.toLocaleString(locale())}
                    </div>
                  </TableCell>
                  <TableCell>
                    <div className="text-right">{c.known ? percent((100 * c.failures) / c.known) : "—"}</div>
                  </TableCell>
                  {errors ? (
                    <>
                      <TableCell>
                        <div className="text-right">{c.affected}</div>
                      </TableCell>
                      <TableCell>
                        <div className="text-right">
                          {c.last_failure ? new Date(c.last_failure).toLocaleString(locale()) : "—"}
                        </div>
                      </TableCell>
                    </>
                  ) : (
                    [c.avg_ms, c.p95_ms, c.duration_ms].map((v, i) => (
                      <TableCell key={i}>
                        <div className="text-right">{v == null ? "—" : duration(v)}</div>
                      </TableCell>
                    ))
                  )}
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}

export function CallTable({ calls, go, tab }: Props) {
  const { t } = useTranslation("ui");
  const errors = tab === "errors";
  const rows = errors
    ? calls.filter((c) => c.failures > 0).sort((a, b) => b.failures - a.failures)
    : calls;
  const tools = rows.filter((c) => c.call_group.startsWith("tool:"));
  const models = tab === "tools" ? [] : rows.filter((c) => c.call_group.startsWith("api:"));
  const inspect = (group: string) => go({ tab: "traces", group, failed: errors ? "1" : null });
  if (!tools.length && !models.length)
    return (
      <Card>
        <CardContent>{t("observability.noCalls")}</CardContent>
      </Card>
    );
  return (
    <>
      {errors && <p className="text-muted-foreground">{t("observability.errorsHint")}</p>}
      {tab === "tools" && (
        <Ranking
          title={t("observability.toolUsage")}
          items={tools.map((c) => ({
            name: callLabel(c.call_group),
            value: c.calls,
            inspect: () => inspect(c.call_group),
          }))}
        />
      )}
      {models.length > 0 && <CallGroup rows={models} tools={false} errors={errors} inspect={inspect} />}
      {tools.length > 0 && <CallGroup rows={tools} tools errors={errors} inspect={inspect} />}
    </>
  );
}
