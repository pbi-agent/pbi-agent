import { useState } from "react";
import { ArrowRightIcon } from "lucide-react";
import { Link } from "react-router-dom";
import type { ScheduleRun } from "../../types";
import { Alert, AlertDescription } from "../ui/alert";
import { Button } from "../ui/button";
import { Segmented, SegmentedItem } from "../ui/segmented";
import { Skeleton } from "../ui/skeleton";
import { RunStatusIcon, statusLabel } from "./RunStatus";
import { dayAndTime, duration } from "./scheduleTimes";
import { useScheduleRuns, type RunFilter } from "./useSchedules";

const REASONS: Record<ScheduleRun["reason"], string | null> = {
  schedule: null,
  catch_up: "caught up later",
  manual: "started by hand",
};

const NOTHING: Record<RunFilter, string> = {
  all: "No runs yet. The first one shows up here.",
  failed: "No failed runs.",
  skipped: "No skipped runs.",
};

/** What the task did, latest first. Each run leads to its session. */
export function ScheduleHistory({ scheduleId }: { scheduleId: string }) {
  const [filter, setFilter] = useState<RunFilter>("all");
  const { runs, isLoading, error, hasNextPage, isFetchingNextPage, fetchNextPage } = useScheduleRuns(scheduleId, filter);
  return (
    <section className="flex flex-col gap-3" aria-labelledby="schedule-history">
      <div className="flex items-center justify-between gap-3">
        <h4 id="schedule-history" className="text-sm font-semibold">History</h4>
        <Segmented value={filter} onValueChange={setFilter} aria-label="Runs to show">
          <SegmentedItem value="all">All</SegmentedItem>
          <SegmentedItem value="failed">Failed</SegmentedItem>
          <SegmentedItem value="skipped">Skipped</SegmentedItem>
        </Segmented>
      </div>
      {error ? <Alert variant="destructive"><AlertDescription>{error.message}</AlertDescription></Alert> : null}
      {isLoading ? <Skeleton className="h-24 w-full" /> : null}
      {!isLoading && !error && runs.length === 0 ? <p className="text-sm text-muted-foreground">{NOTHING[filter]}</p> : null}
      {runs.length > 0 ? (
        <ul className="divide-y rounded-lg border" aria-label="Runs">
          {runs.map((run) => <RunRow key={run.run_id} run={run} />)}
        </ul>
      ) : null}
      {hasNextPage ? (
        <Button type="button" variant="outline" size="sm" className="self-center" disabled={isFetchingNextPage} onClick={() => void fetchNextPage()}>
          {isFetchingNextPage ? "Loading…" : "Show older runs"}
        </Button>
      ) : null}
    </section>
  );
}

function RunRow({ run }: { run: ScheduleRun }) {
  const result = run.error ?? run.summary;
  return (
    <li className="group relative flex items-start gap-3 px-3 py-2.5 text-sm transition-colors first:rounded-t-lg last:rounded-b-lg has-[a]:hover:bg-hover/60">
      <RunStatusIcon status={run.status} className="mt-0.5" />
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="font-medium">{dayAndTime(run.started_at ?? run.due_at ?? run.created_at)}</span>
          <span className="text-muted-foreground">
            {[
              statusLabel(run.status),
              run.started_at && run.finished_at ? duration(run.started_at, run.finished_at) : null,
              REASONS[run.reason],
            ].filter(Boolean).join(" · ")}
          </span>
        </div>
        {result ? <p className="line-clamp-2 break-words text-muted-foreground">{result}</p> : null}
      </div>
      {run.session_id ? (
        <Link
          to={`/sessions/${encodeURIComponent(run.session_id)}`}
          aria-label={`Open session from ${dayAndTime(run.started_at ?? run.created_at)}`}
          // The whole row leads there.
          className="flex shrink-0 items-center gap-1 rounded-sm font-medium text-primary outline-none after:absolute after:inset-0 focus-visible:ring-3 focus-visible:ring-ring/50"
        >
          <span className="max-sm:sr-only">Open session</span>
          <ArrowRightIcon aria-hidden="true" className="size-4" />
        </Link>
      ) : null}
    </li>
  );
}
