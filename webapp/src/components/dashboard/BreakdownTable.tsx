import { useTranslation } from "react-i18next";
import { decimal, locale, usd } from "@/i18n/format";
import { useState } from "react";
import type { ProviderBreakdown } from "../../types";
import { Button } from "../ui/button";
import { Empty, EmptyDescription, EmptyHeader } from "../ui/empty";
import { Card, CardContent, CardHeader, CardTitle } from "../ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "../ui/table";

type SortKey =
  | "provider"
  | "model"
  | "run_count"
  | "p95_ms"
  | "total_tokens"
  | "total_cost"
  | "avg_duration_ms"
  | "error_count";

type BreakdownTableProps = {
  breakdown: ProviderBreakdown[];
  inspect: (row: ProviderBreakdown) => void;
};

function formatNumber(n: number): string {
  if (n >= 1_000_000) return `${decimal(n / 1_000_000, 1)}M`;
  if (n >= 1_000) return `${decimal(n / 1_000, 1)}K`;
  return n.toLocaleString(locale());
}

function formatCost(value: number): string {
  if (value >= 100) return usd(value, 0);
  if (value >= 1) return usd(value, 2);
  return usd(value, 4);
}

function formatDuration(ms: number | null): string {
  if (ms == null) return "--";
  if (ms < 1_000) return `${Math.round(ms)}ms`;
  return `${decimal(ms / 1_000, 1)}s`;
}

export function BreakdownTable({ breakdown, inspect }: BreakdownTableProps) {
  const { t: msg } = useTranslation("ui");
  const [sortKey, setSortKey] = useState<SortKey>("total_tokens");
  const [sortAsc, setSortAsc] = useState(false);

  const sorted = [...breakdown].sort((a, b) => {
    const av = a[sortKey] ?? "";
    const bv = b[sortKey] ?? "";
    if (typeof av === "number" && typeof bv === "number") {
      return sortAsc ? av - bv : bv - av;
    }
    return sortAsc ? String(av).localeCompare(String(bv)) : String(bv).localeCompare(String(av));
  });

  function toggleSort(key: SortKey) {
    if (sortKey === key) {
      setSortAsc(!sortAsc);
    } else {
      setSortKey(key);
      setSortAsc(false);
    }
  }

  function sortIndicator(key: SortKey) {
    if (sortKey !== key) return null;
    return <span className="text-xs">{sortAsc ? "\u25B2" : "\u25BC"}</span>;
  }

  if (breakdown.length === 0) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>{msg("dashboard.providerModelBreakdown")}</CardTitle>
        </CardHeader>
        <CardContent>
          <Empty>
            <EmptyHeader>
              <EmptyDescription>{msg("dashboard.noRunDataAvailable")}</EmptyDescription>
            </EmptyHeader>
          </Empty>
        </CardContent>
      </Card>
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>{msg("dashboard.providerModelBreakdown")}</CardTitle>
      </CardHeader>
      <CardContent>
        <div className="min-w-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>
                  <Button variant="ghost" size="sm" onClick={() => toggleSort("provider")}>
                    {msg("common.provider")} {sortIndicator("provider")}
                  </Button>
                </TableHead>
                <TableHead>
                  <Button variant="ghost" size="sm" onClick={() => toggleSort("model")}>
                    {msg("common.model")} {sortIndicator("model")}
                  </Button>
                </TableHead>
                <TableHead>
                  <Button variant="ghost" size="sm" onClick={() => toggleSort("run_count")}>
                    {msg("common.runs")} {sortIndicator("run_count")}
                  </Button>
                </TableHead>
                <TableHead>
                  <Button variant="ghost" size="sm" onClick={() => toggleSort("total_tokens")}>
                    {msg("dashboard.tokens")} {sortIndicator("total_tokens")}
                  </Button>
                </TableHead>
                <TableHead>
                  <Button variant="ghost" size="sm" onClick={() => toggleSort("total_cost")}>
                    {msg("dashboard.cost")} {sortIndicator("total_cost")}
                  </Button>
                </TableHead>
                <TableHead>
                  <Button variant="ghost" size="sm" onClick={() => toggleSort("avg_duration_ms")}>
                    {msg("dashboard.avgDuration")} {sortIndicator("avg_duration_ms")}
                  </Button>
                </TableHead>
                <TableHead>
                  <Button variant="ghost" size="sm" onClick={() => toggleSort("error_count")}>
                    {msg("common.errors")} {sortIndicator("error_count")}
                  </Button>
                </TableHead>
                <TableHead>{msg("observability.completion")}</TableHead>
                <TableHead>
                  <Button variant="ghost" size="sm" onClick={() => toggleSort("p95_ms")}>
                    {msg("observability.tail")} {sortIndicator("p95_ms")}
                  </Button>
                </TableHead>
                <TableHead>{msg("observability.costRun")}</TableHead>
                <TableHead>{msg("observability.cache")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {sorted.map((row, i) => (
                <TableRow key={`${row.provider ?? "provider"}-${row.model ?? "model"}-${i}`}>
                  <TableCell>{row.provider ?? "--"}</TableCell>
                  <TableCell>
                    <Button variant="link" size="sm" disabled={!row.model} onClick={() => inspect(row)}>
                      {row.model ?? "--"}
                    </Button>
                  </TableCell>
                  <TableCell>{row.run_count}</TableCell>
                  <TableCell>{formatNumber(row.total_tokens)}</TableCell>
                  <TableCell>{formatCost(row.total_cost)}</TableCell>
                  <TableCell>{formatDuration(row.avg_duration_ms)}</TableCell>
                  <TableCell>
                    <span className={row.error_count > 0 ? "text-destructive" : undefined}>
                      {row.error_count}
                    </span>
                  </TableCell>
                  <TableCell>{decimal((100 * row.completed_runs) / row.run_count, 1)}%</TableCell>
                  <TableCell>{formatDuration(row.p95_ms)}</TableCell>
                  <TableCell>{formatCost(row.total_cost / row.run_count)}</TableCell>
                  <TableCell>
                    {row.input_tokens ? `${decimal((100 * row.cached_tokens) / row.input_tokens, 1)}%` : "—"}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      </CardContent>
    </Card>
  );
}
