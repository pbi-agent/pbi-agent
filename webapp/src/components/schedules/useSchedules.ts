import { useEffect } from "react";
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { create } from "zustand";
import { persist } from "zustand/middleware";
import { deleteSchedule, fetchScheduleRuns, fetchSchedules, runSchedule, stopSchedule, updateSchedule } from "../../api";
import type { Schedule, ScheduleRun } from "../../types";

/** Tasks can also change in a terminal, which sends no events. */
const REFETCH_INTERVAL_MS = 60_000;
const RUNS_PER_PAGE = 25;

export type RunFilter = "all" | Extract<ScheduleRun["status"], "failed" | "skipped">;

export function useSchedules() {
  return useQuery({
    queryKey: ["schedules"],
    queryFn: fetchSchedules,
    refetchInterval: REFETCH_INTERVAL_MS,
  });
}

export function useScheduleRuns(scheduleId: string, filter: RunFilter) {
  const query = useInfiniteQuery({
    queryKey: ["schedule-runs", scheduleId, filter],
    queryFn: ({ pageParam }) => fetchScheduleRuns(scheduleId, {
      status: filter === "all" ? undefined : filter,
      limit: RUNS_PER_PAGE,
      offset: pageParam,
    }),
    initialPageParam: 0,
    getNextPageParam: (page, pages) => (page.length < RUNS_PER_PAGE ? undefined : pages.length * RUNS_PER_PAGE),
    refetchInterval: REFETCH_INTERVAL_MS,
  });
  // A new run moves the others down, so two pages can hold the same one.
  const runs = new Map(query.data?.pages.flat().map((run) => [run.run_id, run]));
  return { ...query, runs: [...runs.values()] };
}

export function useScheduleActions() {
  const client = useQueryClient();
  const refresh = () => Promise.all([
    client.invalidateQueries({ queryKey: ["schedules"] }),
    client.invalidateQueries({ queryKey: ["schedule-runs"] }),
  ]);
  return {
    toggle: useMutation({
      mutationFn: (schedule: Schedule) => updateSchedule(schedule.schedule_id, { enabled: !schedule.enabled }),
      onSettled: refresh,
    }),
    run: useMutation({ mutationFn: runSchedule, onSettled: refresh }),
    stop: useMutation({ mutationFn: stopSchedule, onSettled: refresh }),
    remove: useMutation({ mutationFn: deleteSchedule, onSettled: refresh }),
  };
}

type SeenFailures = {
  /** The failed run of each task that was on screen last. */
  runs: Record<string, string>;
  markSeen: (runs: Record<string, string>) => void;
};

export const useSeenFailures = create<SeenFailures>()(
  persist(
    (set) => ({
      runs: {},
      markSeen: (runs) => set((state) => ({ runs: { ...state.runs, ...runs } })),
    }),
    { name: "pbi-agent.schedules-seen", version: 1, partialize: ({ runs }) => ({ runs }) },
  ),
);

function failedRuns(schedules: Schedule[]): Record<string, string> {
  return Object.fromEntries(schedules.flatMap(({ schedule_id, last_run }) => (
    last_run?.status === "failed" ? [[schedule_id, last_run.run_id]] : []
  )));
}

const NO_SCHEDULES: Schedule[] = [];

export function useScheduleList(): Schedule[] {
  return useSchedules().data?.schedules ?? NO_SCHEDULES;
}

/** Counts tasks whose last run failed since somebody looked at them. */
export function useUnseenFailures(): number {
  const schedules = useScheduleList();
  const seen = useSeenFailures((state) => state.runs);
  return Object.entries(failedRuns(schedules)).filter(([id, run]) => seen[id] !== run).length;
}

export function useMarkFailuresSeen(schedules: Schedule[]) {
  const markSeen = useSeenFailures((state) => state.markSeen);
  useEffect(() => {
    markSeen(failedRuns(schedules));
  }, [schedules, markSeen]);
}
