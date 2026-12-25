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
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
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

export function DashboardPage() {
  const [{ start, end }, setRange] = useState(() => recent(14));
  const [scope, setScope] = useState<"workspace" | "global">("workspace");
  const valid = start.length === 10 && end.length === 10 && start <= end;
  const endDate = `${end}T23:59:59Z`;
  const [byType, setByType] = useState(false);
  const [mode, setMode] = useState<"tokens" | "cumulative">("tokens");
  const [filters, setFilters] = useState<RunFilters>({});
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
    <div className="min-w-0 flex-1 overflow-y-auto p-4 sm:p-6">
      <Tabs
        defaultValue="trends"
        className="@container mx-auto w-full max-w-6xl"
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-2xl font-semibold tracking-tight">Token usage</h2>
          <ToggleGroup
            type="single"
            variant="outline"
            size="sm"
            aria-label="Scope"
            value={scope}
            onValueChange={(value) => {
              if (value === "workspace" || value === "global") setScope(value);
            }}
          >
            <ToggleGroupItem value="workspace">Workspace</ToggleGroupItem>
            <ToggleGroupItem value="global">Global</ToggleGroupItem>
          </ToggleGroup>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b py-3">
          <TabsList variant="line" aria-label="Dashboard view">
            <TabsTrigger value="trends">
              <ChartColumnIcon />
              Trends
            </TabsTrigger>
            <TabsTrigger value="data">
              <TableIcon />
              Data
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
                    onClick={() => setRange(preset)}
                  >
                    {days}D
                  </Button>
                );
              })}
              <span className="ml-1 @xl:hidden">UTC</span>
            </div>
            <div className="flex w-full items-center gap-2 @xl:w-auto">
              <Input
                className="flex-1 @xl:w-auto"
                type="date"
                aria-label="Start date"
                value={start}
                onChange={(e) => setRange({ start: e.target.value, end })}
              />
              <span>to</span>
              <Input
                className="flex-1 @xl:w-auto"
                type="date"
                aria-label="End date"
                value={end}
                onChange={(e) => setRange({ start, end: e.target.value })}
              />
            </div>
            <span className="hidden @xl:inline">UTC</span>
          </div>
        </div>
        {!valid ? (
          <p role="alert">
            Choose a valid date range with the start on or before the end.
          </p>
        ) : (
          <>
            <div
              className="mb-3 flex flex-wrap items-center gap-2"
              role="group"
              aria-label="Dashboard filters"
            >
              {(
                [
                  ["provider", "Provider", "providers"],
                  ["model", "Model", "models"],
                  ["status", "Status", "statuses"],
                ] as const
              ).map(([key, title, list]) => {
                const selected = filters[key];
                const values = new Set(options.data?.[list]);
                if (selected) values.add(selected);
                return (
                  <Select
                    key={key}
                    value={toSelectValue(selected)}
                    onValueChange={(value) =>
                      setFilters({
                        ...filters,
                        [key]: fromSelectValue(value) || undefined,
                      })
                    }
                  >
                    <SelectTrigger
                      size="sm"
                      className="max-w-full"
                      aria-label={`${title} filter`}
                    >
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value={EMPTY_SELECT_VALUE}>
                        All {list}
                      </SelectItem>
                      {Array.from(values).map((value) => (
                        <SelectItem key={value} value={value}>
                          {value}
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
                  onClick={() => setFilters({})}
                >
                  Clear filters
                </Button>
              )}
              {options.isError && (
                <span role="alert">Could not load filter options.</span>
              )}
            </div>
            {stats.isError && (
              <Alert variant="destructive">
                <AlertTriangleIcon />
                <AlertDescription>
                  Failed to load dashboard data. Please try again.
                </AlertDescription>
              </Alert>
            )}
            <TabsContent value="trends">
              {stats.isLoading && <Skeleton role="status" aria-label="Loading trends" className="h-80 w-full" />}
              {stats.data && (
                <TokenTrends
                  {...{ mode, setMode, byType, setByType }}
                  models={options.data?.models ?? []}
                  stats={stats.data}
                  start={start}
                  end={end}
                />
              )}
            </TabsContent>
            <TabsContent value="data" className="min-w-0">
              <div className="flex flex-col gap-5">
                <div className="h-64 overflow-auto">
                  {stats.isLoading && <Skeleton role="status" aria-label="Loading breakdown" className="size-full" />}
                  {stats.data && <BreakdownTable breakdown={stats.data.breakdown} />}
                </div>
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
  );
}
