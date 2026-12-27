import { useTranslation } from "react-i18next";
import { folderName } from "@/lib/folderName";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangleIcon, PlusIcon } from "lucide-react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { fetchConfigBootstrap } from "../../api";
import { cn } from "../../lib/utils";
import type { ModelProfileView, Schedule } from "../../types";
import { EmptyState } from "../shared/EmptyState";
import { PageHeader } from "../shared/PageHeader";
import { Alert, AlertDescription } from "../ui/alert";
import { Button } from "../ui/button";
import { Skeleton } from "../ui/skeleton";
import { Switch } from "../ui/switch";
import { RunStatusIcon, statusLabel } from "./RunStatus";
import { ScheduleDetails } from "./ScheduleDetails";
import { ScheduleForm } from "./ScheduleForm";
import { dayAndTime, describeCron } from "./scheduleTimes";
import { useMarkFailuresSeen, useScheduleActions, useScheduleList, useSchedules } from "./useSchedules";

function ScheduleRow({ schedule, selected, onToggle }: { schedule: Schedule; selected: boolean; onToggle: () => void }) {
  const { t: msg } = useTranslation("ui");
  const run = schedule.active_run ?? schedule.last_run;
  return (
    <li
      data-active={selected || undefined}
      className="relative flex items-center gap-3 rounded-md px-3 py-2.5 transition-colors hover:bg-hover @3xl/schedules:data-active:bg-primary/10"
    >
      <Link
        to={`/schedules/${encodeURIComponent(schedule.schedule_id)}`}
        aria-current={selected ? "page" : undefined}
        className="flex min-w-0 flex-1 flex-col gap-0.5 rounded-sm outline-none after:absolute after:inset-0 after:rounded-md focus-visible:after:ring-3 focus-visible:after:ring-ring/50"
      >
        <span className={cn("truncate text-sm font-medium", !schedule.enabled && "text-muted-foreground")}>{schedule.name}</span>
        <span dir="rtl" className="truncate text-left text-xs text-muted-foreground" title={schedule.workspace_path}><bdi dir="ltr">{folderName(schedule.workspace_path)}</bdi></span>
        <span className="truncate text-xs text-muted-foreground">
          {schedule.enabled ? describeCron(schedule.cron) : msg("schedules.switchedOff")}
        </span>
        <span className="flex min-w-0 items-center gap-1.5 text-xs text-muted-foreground">
          {run ? (
            <>
              <RunStatusIcon status={run.status} className="size-3.5" />
              <span className="truncate">{`${statusLabel(run.status)} · ${dayAndTime(run.started_at ?? run.created_at)}`}</span>
            </>
          ) : msg("schedules.noRunsYet")}
        </span>
      </Link>
      <Switch size="sm" className="z-10" checked={schedule.enabled} onCheckedChange={onToggle} aria-label={msg("schedules.runOnSchedule", { value0: schedule.name })} />
    </li>
  );
}

function ScheduleList({ schedules, selectedId }: { schedules: Schedule[]; selectedId?: string }) {
  const { t: msg } = useTranslation("ui");
  const { toggle } = useScheduleActions();
  return (
    <>
      {toggle.error ? <Alert variant="destructive" className="mb-2"><AlertDescription>{toggle.error.message}</AlertDescription></Alert> : null}
      <ul className="flex flex-col gap-px" aria-label={msg("schedules.scheduledTasks")}>
        {schedules.map((schedule) => (
          <ScheduleRow
            key={schedule.schedule_id}
            schedule={schedule}
            selected={schedule.schedule_id === selectedId}
            onToggle={() => toggle.mutate(schedule)}
          />
        ))}
      </ul>
    </>
  );
}

function NoSchedules({ onCreate }: { onCreate: () => void }) {
  const { t: msg } = useTranslation("ui");
  return (
    <div className="flex flex-1 items-center justify-center p-6">
      <EmptyState
        title={msg("schedules.noScheduledTasksYet")}
        description={msg("schedules.chooseAWorkspaceAndScheduleAPrompt")}
        action={<Button type="button" onClick={onCreate}><PlusIcon data-icon="inline-start" />{msg("common.newTask")}</Button>}
      />
    </div>
  );
}

function LoadingSchedules() {
  const { t: msg } = useTranslation("ui");
  return (
    <div role="status" aria-label={msg("schedules.loadingScheduledTasks")} className="flex flex-col gap-2 p-3">
      {[0, 1, 2].map((row) => <Skeleton key={row} className="h-16 w-full max-w-80" />)}
    </div>
  );
}

/** The list next to a task. Without room for both, the address decides which one shows. */
function ScheduleColumns({ schedules, scheduleId, timeZone, profiles, onEdit }: {
  schedules: Schedule[];
  scheduleId?: string;
  timeZone: string;
  profiles: ModelProfileView[];
  onEdit: (schedule: Schedule) => void;
}) {
  const { t: msg } = useTranslation("ui");
  const selected = scheduleId ? schedules.find((item) => item.schedule_id === scheduleId) : schedules[0];
  return (
    <div className="flex min-h-0 flex-1">
      <div className={cn("min-h-0 w-80 shrink-0 overflow-y-auto border-r p-2 @max-3xl/schedules:w-full @max-3xl/schedules:border-r-0", scheduleId && "@max-3xl/schedules:hidden")}>
        <ScheduleList schedules={schedules} selectedId={selected?.schedule_id} />
      </div>
      <div className={cn("min-h-0 min-w-0 flex-1 overflow-y-auto", !scheduleId && "@max-3xl/schedules:hidden")}>
        {selected ? (
          <ScheduleDetails
            key={selected.schedule_id}
            schedule={selected}
            profiles={profiles}
            timeZone={timeZone}
            onEdit={() => onEdit(selected)}
          />
        ) : (
          <div className="flex h-full items-center justify-center p-6">
            <EmptyState
              title={msg("schedules.thisTaskDoesNotExistAnyMore")}
              action={<Button asChild variant="outline"><Link to="/schedules">{msg("schedules.allScheduledTasks")}</Link></Button>}
            />
          </div>
        )}
      </div>
    </div>
  );
}

const NO_PROFILES: ModelProfileView[] = [];

function useProfiles(): ModelProfileView[] {
  const { data } = useQuery({ queryKey: ["config-bootstrap"], queryFn: fetchConfigBootstrap, staleTime: 30_000 });
  return data?.model_profiles ?? NO_PROFILES;
}

/** Prompts that run by themselves across workspaces, and everything they did. */
export function SchedulesPage() {
  const { t: msg } = useTranslation("ui");
  const navigate = useNavigate();
  const { scheduleId } = useParams<{ scheduleId?: string }>();
  const { data, error } = useSchedules();
  const schedules = useScheduleList();
  const profiles = useProfiles();
  const [form, setForm] = useState<"new" | Schedule | null>(null);
  useMarkFailuresSeen(schedules);
  const createNew = () => setForm("new");

  let content = <LoadingSchedules />;
  if (schedules.length > 0) {
    content = <ScheduleColumns schedules={schedules} scheduleId={scheduleId} timeZone={data?.time_zone ?? ""} profiles={profiles} onEdit={setForm} />;
  } else if (error) {
    content = <div className="p-4"><Alert variant="destructive"><AlertTriangleIcon /><AlertDescription>{error.message}</AlertDescription></Alert></div>;
  } else if (data) {
    content = <NoSchedules onCreate={createNew} />;
  }

  return (
    <section className="@container/schedules flex min-h-0 min-w-0 flex-1 flex-col">
      <PageHeader title={msg("schedules.scheduled")}>
        {schedules.length > 0 ? (
          <Button type="button" variant="ghost" size="sm" title={msg("common.newTask")} onClick={createNew}>
            <PlusIcon data-icon="inline-start" />
            <span className="max-sm:sr-only">{msg("common.newTask")}</span>
          </Button>
        ) : null}
      </PageHeader>
      {content}
      {form && data ? (
        <ScheduleForm
          currentWorkspace={data.current_workspace}
          workspaces={data.workspaces}
          schedule={form === "new" ? undefined : form}
          profiles={profiles}
          onSaved={(saved) => {
            setForm(null);
            void navigate(`/schedules/${encodeURIComponent(saved.schedule_id)}`);
          }}
          onClose={() => setForm(null)}
        />
      ) : null}
    </section>
  );
}
