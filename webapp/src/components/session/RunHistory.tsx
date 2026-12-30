import { useTranslation } from "react-i18next";
import { usd } from "@/i18n/format";
import { useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { fetchSessionRuns } from "../../api";
import type { RunSession, UsagePayload } from "../../types";
import { StatusPill, statusText } from "../shared/StatusPill";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "../ui/dropdown-menu";
import { LoadingSpinner } from "../shared/LoadingSpinner";
import { ContextTooltip } from "./ContextTooltip";
import { RunDetailModal } from "./RunDetailModal";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";
import { ContextUsage, UsageBar } from "./UsageBar";

export function RunHistory({
  sessionId,
  compactThreshold,
  usage,
}: {
  /** Null when there is no run list to show, e.g. new sessions and sub-agents. */
  sessionId: string | null;
  compactThreshold: number | null;
  usage: UsagePayload | null;
}) {
  const { t: msg } = useTranslation("ui");
  const [selectedRun, setSelectedRun] = useState<RunSession | null>(null);
  const [isOpen, setIsOpen] = useState(false);
  const [isTooltipOpen, setIsTooltipOpen] = useState(false);
  const menuReturnsFocus = useRef(false);

  const runsQuery = useQuery({
    queryKey: ["session-runs", sessionId],
    queryFn: () => fetchSessionRuns(sessionId ?? ""),
    enabled: sessionId !== null,
    staleTime: 0,
    refetchInterval: (query) => {
      const runs = query.state.data ?? [];
      return runs.some((run) => isRunActive(run.status)) ? 2_000 : false;
    },
  });

  const runs = [...(runsQuery.data ?? [])].sort(compareRunsNewestFirst);
  const hasRuns = runs.length > 0;

  return (
    <>
      <DropdownMenu open={isOpen} onOpenChange={(open) => {
        setIsOpen(open);
        if (open && sessionId !== null) void runsQuery.refetch();
      }}>
        <div className="relative inline-flex">
          <Tooltip open={isTooltipOpen && !isOpen} onOpenChange={setIsTooltipOpen}>
            <TooltipTrigger
              asChild
              onFocus={(event) => {
                if (menuReturnsFocus.current) event.preventDefault();
              }}
            >
              <DropdownMenuTrigger asChild>
                <UsageBar
                  interactive={sessionId !== null}
                  compactThreshold={compactThreshold}
                  usage={usage}
                />
              </DropdownMenuTrigger>
            </TooltipTrigger>
            <TooltipContent side="top">
              <ContextTooltip sessionId={sessionId} compactThreshold={compactThreshold} usage={usage} />
            </TooltipContent>
          </Tooltip>

          <DropdownMenuContent
            side="top"
            align="end"
            className="w-72"
            onCloseAutoFocus={() => {
              // The closing menu focuses its trigger, which must not reopen the tooltip.
              menuReturnsFocus.current = true;
              window.setTimeout(() => { menuReturnsFocus.current = false; });
            }}
          >
            <ContextUsage compactThreshold={compactThreshold} usage={usage} />
            {sessionId !== null ? <DropdownMenuSeparator /> : null}
            {sessionId === null ? null : runsQuery.isLoading ? (
              <div className="flex items-center justify-center p-5 text-xs text-muted-foreground">
                <LoadingSpinner size="sm" />
              </div>
            ) : runsQuery.isError ? (
              <div className="flex items-center justify-center p-5 text-xs text-muted-foreground">{msg("common.failedToLoadRuns")}</div>
            ) : !hasRuns ? (
              <div className="flex items-center justify-center p-5 text-xs text-muted-foreground">{msg("session.noRunsRecordedYet")}</div>
            ) : (
              <>
                <DropdownMenuLabel>{msg("common.runs")}</DropdownMenuLabel>
                <div className="max-h-80 overflow-y-auto">
                  {runs.map((run) => (
                    <RunRow
                      key={run.run_session_id}
                      run={run}
                      onSelect={() => setSelectedRun(run)}
                    />
                  ))}
                </div>
              </>
            )}
          </DropdownMenuContent>
        </div>
      </DropdownMenu>

      {selectedRun ? (
        <RunDetailModal
          runSessionId={selectedRun.run_session_id}
          onClose={() => setSelectedRun(null)}
        />
      ) : null}
    </>
  );
}

function RunRow({
  run,
  onSelect,
}: {
  run: RunSession;
  onSelect: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  const agentLabel = run.agent_name ?? run.agent_type ?? "agent";
  const isActive = isRunActive(run.status);
  const isRoutine = run.status === "completed" || run.status === "ended";

  return (
    <DropdownMenuItem className="cursor-pointer" onSelect={onSelect}>
      <span className="min-w-0 flex-1 truncate font-medium" title={agentLabel}>{agentLabel}</span>
      {!isRoutine ? (
        <StatusPill status={run.status} size="meta">
          {isActive ? (run.status === "waiting_for_input" ? msg("session.needsInput") : statusText("running")) : statusText(run.status)}
        </StatusPill>
      ) : null}
      {!isActive ? (
        <span className="flex shrink-0 gap-2 text-right text-xs tabular-nums">
          <span className="min-w-12 text-muted-foreground">{formatDuration(run.total_duration_ms)}</span>
          <span className="min-w-12">{formatCost(run.estimated_cost_usd)}</span>
        </span>
      ) : null}
    </DropdownMenuItem>
  );
}

function isRunActive(status: string): boolean {
  return !["completed", "interrupted", "ended", "failed", "stale"].includes(status);
}

function compareRunsNewestFirst(a: RunSession, b: RunSession): number {
  return new Date(b.started_at).getTime() - new Date(a.started_at).getTime();
}

function formatDuration(durationMs: number | null): string | null {
  if (durationMs === null) return null;
  if (durationMs <= 0) return "0s";
  const totalSeconds = Math.max(1, Math.round(durationMs / 1000));
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  if (hours > 0) return `${hours}h${minutes}m`;
  if (minutes > 0) return `${minutes}m${seconds}s`;
  return `${seconds}s`;
}

function formatCost(cost: number): string {
  if (cost === 0) return "$0.00";
  if (cost >= 0.01) return usd(cost, 2);
  return `<${usd(0.01, 2)}`;
}
