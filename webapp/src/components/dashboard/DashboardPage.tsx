import { statusText } from "../shared/StatusPill";
import { useTranslation } from "react-i18next";
import {
  EMPTY_SELECT_VALUE,
  fromSelectValue,
  toSelectValue,
} from "../../lib/selectValues";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../ui/select";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { PageHeader } from "../shared/PageHeader";
import { AlertTriangleIcon, ChartColumnIcon, TableIcon } from "lucide-react";
import { fetchDashboardStats, fetchRunFilterValues } from "../../api";
import { Alert, AlertDescription } from "../ui/alert";
import { Button } from "../ui/button";
import { Input } from "../ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../ui/tabs";
import { ToggleGroup, ToggleGroupItem } from "../ui/toggle-group";
import { Skeleton } from "../ui/skeleton";
import { TokenTrends } from "./TokenTrends";
import { BreakdownTable } from "./BreakdownTable";
import { RunsTable, type RunFilters } from "./RunsTable";

// SQLite groups run timestamps by UTC date.
function recent(days: number) {
  const now = new Date();
  const end = now.toISOString().slice(0, 10);
  now.setUTCDate(now.getUTCDate() - days + 1);
  return { start: now.toISOString().slice(0, 10), end };
}

const DEFAULT_DAYS = 14;

function isDate(value: string) {
  return /^\d{4}-\d{2}-\d{2}$/.test(value) && !Number.isNaN(Date.parse(value));
}

type DashboardParam = "tab" | "scope" | "start" | "end" | "provider" | "model" | "status" | "mode" | "stack";

/** The view lives in the URL so it survives a refresh and can be shared. Defaults are left out. */
function useDashboardView() {
  const [params, setParams] = useSearchParams();
  const range = recent(DEFAULT_DAYS);
  const filters: RunFilters = {
    provider: params.get("provider") ?? undefined,
    model: params.get("model") ?? undefined,
    status: params.get("status") ?? undefined,
  };

  function update(changes: Partial<Record<DashboardParam, string | null>>) {
    setParams((current) => {
      const next = new URLSearchParams(current);
      for (const [key, value] of Object.entries(changes)) {
        if (value === null) next.delete(key);
        else next.set(key, value);
      }
      return next;
    }, { replace: true });
  }

  return {
    view: {
      tab: params.get("tab") === "data" ? "data" : "trends",
      scope: params.get("scope") === "global" ? "global" as const : "workspace" as const,
      start: params.get("start") ?? range.start,
      end: params.get("end") ?? range.end,
      mode: params.get("mode") === "cumulative" ? "cumulative" as const : "tokens" as const,
      byType: params.get("stack") === "type",
      filters,
    },
    update,
  };
}

export function DashboardPage() {
  const { t: msg } = useTranslation("ui");
  const { view, update } = useDashboardView();
  const { start, end, scope, byType, mode, filters } = view;
  const valid = isDate(start) && isDate(end) && start <= end;
  const endDate = `${end}T23:59:59Z`;
  const range = { start_date: start, end_date: endDate, scope };
  const options = useQuery({
    queryKey: ["dashboard-run-filter-values", range],
    queryFn: () => fetchRunFilterValues(range),
    enabled: valid,
    staleTime: 60_000,
  });
  const stats = useQuery({
    queryKey: ["dashboard-stats", range, filters],
    queryFn: () => fetchDashboardStats({ ...range, ...filters }),
    enabled: valid,
    staleTime: 15_000,
  });

  return (
    <section className="flex min-h-0 min-w-0 flex-1 flex-col">
      <PageHeader title={msg("dashboard.dashboard")}>
        <ToggleGroup
          type="single"
          variant="outline"
          size="sm"
          aria-label={msg("dashboard.scope")}
          value={scope}
          onValueChange={(value) => {
            if (value) update({ scope: value === "global" ? value : null });
          }}
        >
          <ToggleGroupItem value="workspace" title={msg("common.workspace")}>{msg("dashboard.workspaceScope")}</ToggleGroupItem>
          <ToggleGroupItem value="global">{msg("dashboard.global")}</ToggleGroupItem>
        </ToggleGroup>
      </PageHeader>
      <div className="min-h-0 flex-1 overflow-y-auto px-4 pb-4 scrollbar-stable sm:px-6 sm:pb-6">
        <Tabs
          value={view.tab}
          onValueChange={(tab) => update({ tab: tab === "data" ? tab : null })}
          className="@container mx-auto w-full max-w-6xl"
        >
          <div className="flex flex-wrap items-center justify-between gap-3 border-b py-3">
            <TabsList variant="line" aria-label={msg("dashboard.dashboardView")}>
              <TabsTrigger value="trends">
                <ChartColumnIcon />
                {msg("dashboard.trends")}
              </TabsTrigger>
              <TabsTrigger value="data">
                <TableIcon />
                {msg("dashboard.data")}
              </TabsTrigger>
            </TabsList>
            <div className="flex w-full flex-wrap items-center gap-2 text-xs text-muted-foreground @xl:w-auto">
              <div className="flex items-center gap-1">
                {[7, 14, 30, 90].map((days) => {
                  const preset = recent(days);
                  const active = start === preset.start && end === preset.end;
                  return (
                    <Button
                      key={days}
                      variant={active ? "secondary" : "ghost"}
                      size="sm"
                      aria-pressed={active}
                      onClick={() => update(days === DEFAULT_DAYS ? { start: null, end: null } : preset)}
                    >
                      {msg("dashboard.dayPreset", { days })}
                    </Button>
                  );
                })}
                <span className="ml-1 @xl:hidden">UTC</span>
              </div>
              <div className="flex w-full items-center gap-2 @xl:w-auto">
                <Input
                  className="flex-1 @xl:w-auto"
                  type="date"
                  aria-label={msg("dashboard.startDate")}
                  value={start}
                  onChange={(e) => update({ start: e.target.value, end })}
                />
                <span>{msg("dashboard.to")}</span>
                <Input
                  className="flex-1 @xl:w-auto"
                  type="date"
                  aria-label={msg("dashboard.endDate")}
                  value={end}
                  onChange={(e) => update({ start, end: e.target.value })}
                />
              </div>
              <span className="hidden @xl:inline">UTC</span>
            </div>
          </div>
          {!valid ? (
            <p role="alert">
              {msg("dashboard.chooseAValidDateRangeWithThe")}
            </p>
          ) : (
            <>
              <div
                className="mb-3 flex flex-wrap items-center gap-2"
                role="group"
                aria-label={msg("dashboard.dashboardFilters")}
              >
                {(
                  [
                    ["provider", msg("common.provider"), "providers"],
                    ["model", msg("common.model"), "models"],
                    ["status", msg("dashboard.status"), "statuses"],
                  ] as const
                ).map(([key, title, list]) => {
                  const selected = filters[key];
                  const values = new Set(options.data?.[list]);
                  if (selected) values.add(selected);
                  return (
                    <Select
                      key={key}
                      value={toSelectValue(selected)}
                      onValueChange={(value) => update({ [key]: fromSelectValue(value) || null })}
                    >
                      <SelectTrigger
                        size="sm"
                        className="max-w-full"
                        aria-label={msg("dashboard.filter", { value0: title })}
                      >
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value={EMPTY_SELECT_VALUE}>
                          {msg(`dashboard.${list}`)}
                        </SelectItem>
                        {Array.from(values).map((value) => (
                          <SelectItem key={value} value={value}>
                            {key === "status" ? statusText(value) : value}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  );
                })}
                {Object.values(filters).some(Boolean) && (
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => update({ provider: null, model: null, status: null })}
                  >
                    {msg("dashboard.clearFilters")}
                  </Button>
                )}
                {options.isError && (
                  <span role="alert">{msg("dashboard.couldNotLoadFilterOptions")}</span>
                )}
              </div>
              {stats.isError && (
                <Alert variant="destructive">
                  <AlertTriangleIcon />
                  <AlertDescription>
                    {msg("dashboard.failedToLoadDashboardDataPleaseTry")}
                  </AlertDescription>
                </Alert>
              )}
              <TabsContent value="trends">
                {stats.isLoading && <Skeleton role="status" aria-label={msg("dashboard.loadingTrends")} className="h-80 w-full" />}
                {stats.data && (
                  <TokenTrends
                    mode={mode}
                    setMode={(next) => update({ mode: next === "cumulative" ? next : null })}
                    byType={byType}
                    setByType={(next) => update({ stack: next ? "type" : null })}
                    models={options.data?.models ?? []}
                    stats={stats.data}
                    start={start}
                    end={end}
                  />
                )}
              </TabsContent>
              <TabsContent value="data" className="min-w-0">
                <div className="flex flex-col gap-5">
                  {stats.isLoading && <Skeleton role="status" aria-label={msg("dashboard.loadingBreakdown")} className="h-64 w-full" />}
                  {stats.data && <BreakdownTable breakdown={stats.data.breakdown} />}
                  <RunsTable
                    {...filters}
                    startDate={start}
                    endDate={endDate}
                    scope={scope}
                  />
                </div>
              </TabsContent>
            </>
          )}
        </Tabs>
      </div>
    </section>
  );
}
