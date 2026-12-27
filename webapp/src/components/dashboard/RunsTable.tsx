import { useTranslation } from "react-i18next";
import { decimal, locale, usd } from "@/i18n/format";
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { runPath } from "../session/runActivity";
import { AlertTriangleIcon, ArrowUpRightIcon, SearchIcon } from "lucide-react";
import { fetchAllRuns } from "../../api";
import type { AllRunsRun } from "../../types";
import { StatusPill } from "../shared/StatusPill";
import { Skeleton } from "../ui/skeleton";
import { Alert, AlertDescription } from "../ui/alert";
import { Button } from "../ui/button";
import { Empty, EmptyDescription, EmptyHeader } from "../ui/empty";
import { Card, CardContent, CardHeader, CardTitle } from "../ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "../ui/table";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";
import { RunDetailModal } from "../session/RunDetailModal";

export type RunFilters = { status?: string; provider?: string; model?: string };

type RunsTableProps = RunFilters & {
  live?: boolean;
  call_group?: string;
  failures_only?: boolean;
  search?: string;
  startDate?: string;
  endDate?: string;
  scope: "workspace" | "global";
};

const PAGE_SIZE = 25;

function formatDuration(ms: number | null): string {
  if (ms == null) return "--";
  if (ms < 1_000) return `${Math.round(ms)}ms`;
  return `${decimal(ms / 1_000, 1)}s`;
}

function formatCost(value: number): string {
  if (value >= 100) return usd(value, 0);
  if (value >= 1) return usd(value, 2);
  return usd(value, 4);
}

function formatNumber(n: number): string {
  if (n >= 1_000_000) return `${decimal(n / 1_000_000, 1)}M`;
  if (n >= 1_000) return `${decimal(n / 1_000, 1)}K`;
  return n.toLocaleString(locale());
}

function formatTimestamp(iso: string): string {
  try {
    const d = new Date(iso);
    return d.toLocaleString(locale(), {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

type SortKey =
  | "started_at"
  | "total_duration_ms"
  | "estimated_cost_usd"
  | "input_tokens"
  | "output_tokens"
  | "error_count";

function RunSessionTitle({ title }: { title: string | null }) {
  if (!title) return "--";

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span className="block truncate">{title}</span>
      </TooltipTrigger>
      <TooltipContent>{title}</TooltipContent>
    </Tooltip>
  );
}

export function RunsTable({
  startDate,
  endDate,
  scope,
  status,
  provider,
  model,
  call_group,
  failures_only,
  search,
  live,
}: RunsTableProps) {
  const { t: msg } = useTranslation("ui");
  const [page, setPage] = useState(0);
  const [sortBy, setSortBy] = useState<SortKey>("started_at");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  // Detail modal state
  const [params, setParams] = useSearchParams();
  const selectedRunId = params.get("trace");
  function setSelectedRunId(id: string | null) {
    const next = new URLSearchParams(params);
    if (id) next.set("trace", id);
    else next.delete("trace");
    setParams(next, { replace: true });
  }

  // Reset pagination when external filters (date range or scope) change.
  const externalKey = JSON.stringify([
    startDate,
    endDate,
    scope,
    status,
    provider,
    model,
    call_group,
    failures_only,
    search,
  ]);
  const [prevExternalKey, setPrevExternalKey] = useState(externalKey);
  if (externalKey !== prevExternalKey) {
    setPrevExternalKey(externalKey);
    setPage(0);
  }

  const runsQuery = useQuery({
    queryKey: [
      "dashboard-runs",
      page,
      sortBy,
      sortDir,
      call_group,
      failures_only,
      search,
      status,
      provider,
      model,
      startDate,
      endDate,
      scope,
    ],
    queryFn: () =>
      fetchAllRuns({
        call_group,
        failures_only,
        search,
        limit: PAGE_SIZE,
        offset: page * PAGE_SIZE,
        sort_by: sortBy,
        sort_dir: sortDir,
        status,
        provider,
        model,
        start_date: startDate,
        end_date: endDate,
        scope,
      }),
    staleTime: 15_000,
    refetchInterval: live ? 60_000 : false,
  });

  const totalCount = runsQuery.data?.total_count ?? 0;
  const totalPages = Math.max(1, Math.ceil(totalCount / PAGE_SIZE));
  const runs = useMemo(() => runsQuery.data?.runs ?? [], [runsQuery.data?.runs]);
  function toggleSort(key: SortKey) {
    if (sortBy === key) {
      setSortDir(sortDir === "asc" ? "desc" : "asc");
    } else {
      setSortBy(key);
      setSortDir("desc");
    }
    setPage(0);
  }

  function sortIndicator(key: SortKey) {
    if (sortBy !== key) return null;
    return <span className="text-xs">{sortDir === "asc" ? "\u25B2" : "\u25BC"}</span>;
  }

  function handleRowClick(run: AllRunsRun) {
    setSelectedRunId(run.run_session_id);
  }

  return (
    <Card>
      <CardHeader className="flex flex-wrap items-center justify-between">
        <CardTitle>{msg("dashboard.allRuns")}</CardTitle>
        <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
          {totalCount} {msg("shared.total")}
        </span>
      </CardHeader>

      <CardContent>
        {runsQuery.isLoading ? (
          <div role="status" aria-label={msg("dashboard.loadingRuns")} className="space-y-2">
            {Array.from({ length: 6 }, (_, index) => (
              <Skeleton key={index} className="h-8 w-full" />
            ))}
          </div>
        ) : runsQuery.isError ? (
          <Alert variant="destructive">
            <AlertTriangleIcon />
            <AlertDescription>{msg("common.failedToLoadRuns")}</AlertDescription>
          </Alert>
        ) : runs.length === 0 ? (
          <Empty>
            <EmptyHeader>
              <EmptyDescription>{msg("dashboard.noRunsMatchTheCurrentFilters")}</EmptyDescription>
            </EmptyHeader>
          </Empty>
        ) : (
          <>
            <div className="@container min-w-0">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{msg("dashboard.status")}</TableHead>
                    <TableHead>Session</TableHead>
                    <TableHead className="hidden @5xl:table-cell">Agent</TableHead>
                    <TableHead>{msg("common.model")}</TableHead>
                    <TableHead className="hidden @5xl:table-cell">{msg("common.provider")}</TableHead>
                    <TableHead>
                      <Button variant="ghost" size="sm" onClick={() => toggleSort("total_duration_ms")}>
                        {msg("dashboard.duration")} {sortIndicator("total_duration_ms")}
                      </Button>
                    </TableHead>
                    <TableHead>
                      <Button variant="ghost" size="sm" onClick={() => toggleSort("input_tokens")}>
                        {msg("dashboard.inTokens")} {sortIndicator("input_tokens")}
                      </Button>
                    </TableHead>
                    <TableHead>
                      <Button variant="ghost" size="sm" onClick={() => toggleSort("output_tokens")}>
                        {msg("dashboard.outTokens")} {sortIndicator("output_tokens")}
                      </Button>
                    </TableHead>
                    <TableHead>
                      <Button variant="ghost" size="sm" onClick={() => toggleSort("estimated_cost_usd")}>
                        {msg("dashboard.cost")} {sortIndicator("estimated_cost_usd")}
                      </Button>
                    </TableHead>
                    <TableHead>
                      <Button variant="ghost" size="sm" onClick={() => toggleSort("error_count")}>
                        {msg("common.errors")} {sortIndicator("error_count")}
                      </Button>
                    </TableHead>
                    <TableHead>
                      <Button variant="ghost" size="sm" onClick={() => toggleSort("started_at")}>
                        {msg("common.time")} {sortIndicator("started_at")}
                      </Button>
                    </TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {runs.map((run) => (
                    <TableRow
                      key={run.run_session_id}
                      className="cursor-pointer"
                      data-run-id={run.run_session_id}
                      onClick={() => handleRowClick(run)}
                    >
                      <TableCell>
                        <StatusPill status={run.status} size="meta" />
                      </TableCell>
                      <TableCell>
                        <div className="flex items-center gap-1">
                          <button
                            type="button"
                            className="max-w-28 truncate text-left underline decoration-muted-foreground/50 underline-offset-4 hover:decoration-current"
                            aria-label={msg("dashboard.viewRun", {
                              value0: run.session_title || run.run_session_id,
                            })}
                          >
                            <RunSessionTitle title={run.session_title} />
                          </button>
                          <Tooltip>
                            <TooltipTrigger asChild>
                              <Button asChild variant="ghost" size="icon-xs">
                                <Link to={runPath(run.run_session_id, scope, params)} aria-label={`${msg("runAnalysis.open")}: ${run.session_title || run.run_session_id}`} onClick={(event) => event.stopPropagation()}>
                                  <SearchIcon aria-hidden="true" />
                                </Link>
                              </Button>
                            </TooltipTrigger>
                            <TooltipContent>{msg("runAnalysis.open")}</TooltipContent>
                          </Tooltip>
                          {run.can_open_session && run.session_id && (
                            <Tooltip>
                              <TooltipTrigger asChild>
                                <Button asChild variant="ghost" size="icon-xs">
                                  <Link
                                    to={`/sessions/${encodeURIComponent(run.session_id)}`}
                                    aria-label={msg("dashboard.openSession", {
                                      value0: run.session_title || run.session_id,
                                    })}
                                    onClick={(event) => event.stopPropagation()}
                                  >
                                    <ArrowUpRightIcon aria-hidden="true" />
                                  </Link>
                                </Button>
                              </TooltipTrigger>
                              <TooltipContent>{msg("common.openSession")}</TooltipContent>
                            </Tooltip>
                          )}
                        </div>
                      </TableCell>
                      <TableCell className="hidden @5xl:table-cell">{run.agent_name ?? "--"}</TableCell>
                      <TableCell>
                        <span className="font-mono">{run.model ?? "--"}</span>
                      </TableCell>
                      <TableCell className="hidden @5xl:table-cell">{run.provider ?? "--"}</TableCell>
                      <TableCell>{formatDuration(run.total_duration_ms)}</TableCell>
                      <TableCell>{formatNumber(run.input_tokens)}</TableCell>
                      <TableCell>{formatNumber(run.output_tokens)}</TableCell>
                      <TableCell>{formatCost(run.estimated_cost_usd)}</TableCell>
                      <TableCell>
                        <span className={run.error_count > 0 ? "text-destructive" : undefined}>
                          {run.error_count}
                        </span>
                      </TableCell>
                      <TableCell>
                        <span className="whitespace-normal text-muted-foreground">
                          {formatTimestamp(run.started_at)}
                        </span>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>

            {/* Pagination */}
            <div className="flex items-center justify-end gap-3 pt-3">
              <Button variant="outline" size="sm" disabled={page === 0} onClick={() => setPage(page - 1)}>
                {msg("common.previous")}
              </Button>
              <span className="text-sm text-muted-foreground">
                {msg("dashboard.page")} {page + 1} {msg("common.of")} {totalPages}
              </span>
              <Button
                variant="outline"
                size="sm"
                disabled={page >= totalPages - 1}
                onClick={() => setPage(page + 1)}
              >
                {msg("common.next")}
              </Button>
            </div>
          </>
        )}
      </CardContent>

      {/* Run detail modal */}
      {selectedRunId && (
        <RunDetailModal runSessionId={selectedRunId} onClose={() => setSelectedRunId(null)} scope={scope} />
      )}
    </Card>
  );
}
