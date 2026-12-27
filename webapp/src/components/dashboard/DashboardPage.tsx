import { statusText } from "../shared/StatusPill";
import { useTranslation } from "react-i18next";
import { EMPTY_SELECT_VALUE, fromSelectValue, toSelectValue } from "../../lib/selectValues";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../ui/select";
import { useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { PageHeader } from "../shared/PageHeader";
import { AlertTriangleIcon, RefreshCwIcon, TimerIcon, ArrowLeftRightIcon } from "lucide-react";
import { fetchDashboardStats, fetchRunFilterValues } from "../../api";
import { Alert, AlertDescription } from "../ui/alert";
import { Button } from "../ui/button";
import { Input } from "../ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../ui/tabs";
import { ToggleGroup, ToggleGroupItem } from "../ui/toggle-group";
import { Skeleton } from "../ui/skeleton";
import { TokenTrends } from "./TokenTrends";
import { Analytics, tabs, type Section, type Target } from "./Analytics";
import { callLabel } from "./callIdentity";
import { DAY } from "./usageSeries";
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
  return (
    /^\d{4}-\d{2}-\d{2}$/.test(value) &&
    !Number.isNaN(Date.parse(value)) &&
    new Date(value).toISOString().startsWith(value)
  );
}

type DashboardParam =
  | "tab"
  | "scope"
  | "start"
  | "end"
  | "provider"
  | "model"
  | "status"
  | "mode"
  | "stack"
  | "compare"
  | "live"
  | "group"
  | "failed"
  | "trace"
  | "search";

const legacyTabs = new Map([
  ["data", "traces"],
  ["trends", "usage"],
  ["performance", "models"],
]);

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
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        for (const [key, value] of Object.entries(changes)) {
          if (value === null) next.delete(key);
          else next.set(key, value);
        }
        return next;
      },
      { replace: !changes.tab || changes.tab !== "traces" },
    );
  }

  const requested = params.get("tab") ?? "";
  const tab = legacyTabs.get(requested) ?? requested;
  return {
    view: {
      tab: tabs.find((key) => key === tab) ?? "overview",
      group: params.get("group") || undefined,
      failed: params.get("failed") === "1",
      search: params.get("search") || undefined,
      compare: params.get("compare") !== "off",
      live: params.get("live") === "1",
      scope: params.get("scope") === "global" ? ("global" as const) : ("workspace" as const),
      start: params.get("start") ?? range.start,
      end: params.get("end") ?? range.end,
      mode: params.get("mode") === "cumulative" ? ("cumulative" as const) : ("tokens" as const),
      byType: params.get("stack") === "type",
      filters,
    },
    update,
  };
}

function useDashboard() {
  const { view, update } = useDashboardView();
  const { start, end, scope, filters } = view;
  const valid = isDate(start) && isDate(end) && start <= end;
  const endDate = `${end}T23:59:59Z`;
  const range = { start_date: start, end_date: endDate, scope };
  const client = useQueryClient();
  const refresh = () => {
    for (const key of ["dashboard-run-filter-values", "dashboard-stats", "dashboard-runs"])
      void client.invalidateQueries({ queryKey: [key] });
  };
  const go = (target: Target) =>
    update({
      group: null,
      failed: null,
      trace: null,
      search: null,
      ...target,
      tab: target.tab === "overview" ? null : target.tab,
    });
  const includeCalls = ["models", "tools", "errors"].includes(view.tab);
  const interval = view.live ? 60_000 : false;
  const options = useQuery({
    refetchInterval: interval,
    queryKey: ["dashboard-run-filter-values", range],
    queryFn: () => fetchRunFilterValues(range),
    enabled: valid,
    staleTime: 60_000,
  });
  const stats = useQuery({
    refetchInterval: interval,
    queryKey: ["dashboard-stats", range, filters, includeCalls],
    queryFn: () =>
      fetchDashboardStats({ ...range, ...filters, ...(includeCalls ? { include_calls: true } : {}) }),
    enabled: valid,
    staleTime: 15_000,
  });

  const before = (date: string, ms: number) => new Date(Date.parse(date) - ms).toISOString().slice(0, 10);
  const prior = valid
    ? {
        start_date: before(start, Date.parse(end) - Date.parse(start) + DAY),
        end_date: before(start, DAY) + "T23:59:59Z",
        scope,
      }
    : range;
  const previous = useQuery({
    queryKey: ["dashboard-stats", prior, filters, false],
    queryFn: () => fetchDashboardStats({ ...prior, ...filters }),
    enabled: valid && view.compare && view.tab === "overview",
    staleTime: 60_000,
  });
  return { view, update, valid, refresh, go, options, stats, previous, endDate, prior };
}
function Panels({ dashboard }: { dashboard: ReturnType<typeof useDashboard> }) {
  const { t: msg } = useTranslation("ui");
  const { view, update, stats, options, previous, go, endDate } = dashboard;
  const { start, end, byType, mode, scope, filters } = view;
  return (
    <TabsContent value={view.tab} className="min-w-0">
      <div className="flex flex-col gap-4 tabular-nums">
        {stats.isLoading && (
          <Skeleton role="status" aria-label={msg("dashboard.loadingTrends")} className="h-80 w-full" />
        )}
        {view.tab === "overview" && view.compare && previous.isError && (
          <span role="alert">{msg("observability.unavailable")}</span>
        )}
        {view.tab === "overview" && view.compare && previous.data && (
          <span className="text-xs text-muted-foreground">
            {msg("observability.previous")} · {dashboard.prior.start_date} –{" "}
            {dashboard.prior.end_date.slice(0, 10)} UTC
          </span>
        )}
        {stats.data && view.tab !== "traces" && (
          <>
            {(Date.parse(end) - Date.parse(start)) / DAY >= 120 && (
              <span className="text-xs text-muted-foreground">{msg("observability.activeDays")}</span>
            )}
            <Analytics
              stats={stats.data}
              previous={view.compare ? previous.data : undefined}
              start={start}
              end={end}
              tab={view.tab}
              go={go}
            />
          </>
        )}
        {stats.data && view.tab === "usage" && (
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
        {view.tab === "traces" && (
          <>
            <form
              className="flex flex-wrap items-center gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                update({
                  search: e.currentTarget.querySelector("input")!.value.trim() || null,
                });
              }}
            >
              <Input
                key={view.search}
                className="max-w-sm"
                type="search"
                name="search"
                aria-label={msg("observability.search")}
                placeholder={msg("observability.search")}
                defaultValue={view.search ?? ""}
              />
              <Button size="sm" variant="outline" type="submit">
                {msg("observability.inspect")}
              </Button>
              {view.group && (
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  onClick={() => update({ group: null, failed: null })}
                >
                  {callLabel(view.group)} {view.failed ? msg("observability.failures") : ""} ×
                </Button>
              )}
              {view.search && (
                <Button type="button" size="sm" variant="ghost" onClick={() => update({ search: null })}>
                  {msg("observability.clear")}
                </Button>
              )}
            </form>
            <RunsTable
              call_group={view.group}
              failures_only={view.failed}
              search={view.search}
              live={view.live}
              {...filters}
              startDate={start}
              endDate={endDate}
              scope={scope}
            />
          </>
        )}
      </div>
    </TabsContent>
  );
}
export function DashboardPage() {
  const { t: msg } = useTranslation("ui");
  const dashboard = useDashboard();
  const { view, update, valid, refresh, go, options, stats } = dashboard;
  const { start, end, scope, filters } = view;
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
          <ToggleGroupItem value="workspace" title={msg("common.workspace")}>
            {msg("dashboard.workspaceScope")}
          </ToggleGroupItem>
          <ToggleGroupItem value="global">{msg("dashboard.global")}</ToggleGroupItem>
        </ToggleGroup>
      </PageHeader>
      <div className="min-h-0 flex-1 overflow-y-auto px-4 pb-4 scrollbar-stable sm:px-6 sm:pb-6">
        <Tabs
          value={view.tab}
          onValueChange={(tab) => go({ tab: tab as Section })}
          className="@container mx-auto w-full max-w-screen-2xl"
        >
          <div className="overflow-x-auto border-b py-2">
            <TabsList variant="line" aria-label={msg("dashboard.dashboardView")}>
              {tabs.map((key) => (
                <TabsTrigger key={key} value={key}>
                  {msg(`observability.${key}`)}
                </TabsTrigger>
              ))}
            </TabsList>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 py-1">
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
            <div className="ml-auto flex items-center gap-1">
              {view.tab === "overview" && (
                <Button
                  size="sm"
                  variant={view.compare ? "secondary" : "outline"}
                  aria-pressed={view.compare}
                  onClick={() => update({ compare: view.compare ? "off" : null })}
                >
                  <ArrowLeftRightIcon />
                  {msg("observability.compare")}
                </Button>
              )}
              <Button
                size="icon-sm"
                variant={view.live ? "secondary" : "ghost"}
                aria-pressed={view.live}
                title={msg("observability.live")}
                aria-label={msg("observability.live")}
                onClick={() => update({ live: view.live ? null : "1" })}
              >
                <TimerIcon />
              </Button>
              <Button
                size="icon-sm"
                variant="ghost"
                title={msg("observability.refresh")}
                aria-label={msg("observability.refresh")}
                onClick={refresh}
              >
                <RefreshCwIcon className={stats.isFetching ? "animate-spin" : undefined} />
              </Button>
            </div>
          </div>
          {!valid ? (
            <p role="alert">{msg("dashboard.chooseAValidDateRangeWithThe")}</p>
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
                        <SelectItem value={EMPTY_SELECT_VALUE}>{msg(`dashboard.${list}`)}</SelectItem>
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
                {options.isError && <span role="alert">{msg("dashboard.couldNotLoadFilterOptions")}</span>}
              </div>
              {stats.isError && (
                <Alert variant="destructive">
                  <AlertTriangleIcon />
                  <AlertDescription>{msg("dashboard.failedToLoadDashboardDataPleaseTry")}</AlertDescription>
                </Alert>
              )}
              <Panels dashboard={dashboard} />
            </>
          )}
        </Tabs>
      </div>
    </section>
  );
}
