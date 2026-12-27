import { useState, type ReactNode } from "react";
import { ArrowLeftIcon, PencilIcon, PlayIcon, SquareIcon, Trash2Icon, TriangleAlertIcon } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import type { ModelProfileView, Schedule } from "../../types";
import { DeleteConfirmModal } from "../settings/DeleteConfirmModal";
import { Alert, AlertDescription } from "../ui/alert";
import { Button } from "../ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";
import { ScheduleHistory } from "./ScheduleHistory";
import { dayAndTime, describeCron } from "./scheduleTimes";
import { useScheduleActions } from "./useSchedules";

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-0.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-sm break-words">{children}</dd>
    </div>
  );
}

function profileName(schedule: Schedule, profiles: ModelProfileView[]): string {
  const active = profiles.find((profile) => profile.is_active_default);
  if (schedule.profile_id === null) return active ? `Active one (${active.name})` : "Active one";
  return profiles.find((profile) => profile.id === schedule.profile_id)?.name ?? schedule.profile_id;
}

export function ScheduleDetails({ schedule, profiles, timeZone, onEdit }: {
  schedule: Schedule;
  profiles: ModelProfileView[];
  timeZone: string;
  onEdit: () => void;
}) {
  const navigate = useNavigate();
  const { run, stop, remove } = useScheduleActions();
  const [deleting, setDeleting] = useState(false);
  const working = schedule.active_run !== null;
  // The delete dialog closes at once, so a refusal shows here.
  const error = run.error ?? stop.error ?? remove.error;
  return (
    <article className="mx-auto flex w-full max-w-3xl flex-col gap-6 p-4 sm:p-6" aria-labelledby="schedule-name">
      <div className="flex flex-col gap-3">
        <Link to="/schedules" className="flex items-center gap-1 self-start text-sm text-muted-foreground hover:text-foreground @3xl/schedules:hidden">
          <ArrowLeftIcon aria-hidden="true" className="size-4" />
          All scheduled tasks
        </Link>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <h3 id="schedule-name" className="min-w-0 font-heading text-lg font-medium break-words">{schedule.name}</h3>
          <div className="flex shrink-0 items-center gap-2">
            {working ? (
              <Button type="button" variant="outline" size="sm" disabled={stop.isPending} onClick={() => stop.mutate(schedule.schedule_id)}>
                <SquareIcon data-icon="inline-start" />
                Stop
              </Button>
            ) : (
              <Button type="button" size="sm" disabled={run.isPending} onClick={() => run.mutate(schedule.schedule_id)}>
                <PlayIcon data-icon="inline-start" />
                Run now
              </Button>
            )}
            <Button type="button" variant="outline" size="sm" onClick={onEdit}>
              <PencilIcon data-icon="inline-start" />
              Edit
            </Button>
            <Tooltip>
              <TooltipTrigger asChild>
                <Button type="button" variant="ghost" size="icon-sm" aria-label="Delete task" onClick={() => setDeleting(true)}>
                  <Trash2Icon />
                </Button>
              </TooltipTrigger>
              <TooltipContent>Delete task</TooltipContent>
            </Tooltip>
          </div>
        </div>
        {error ? <Alert variant="destructive"><AlertDescription>{error.message}</AlertDescription></Alert> : null}
        {schedule.problem ? (
          <Alert variant="destructive">
            <TriangleAlertIcon />
            <AlertDescription>{schedule.problem} Edit the task and choose another one.</AlertDescription>
          </Alert>
        ) : null}
      </div>
      <dl className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="break-all sm:col-span-2"><Fact label="Workspace">{schedule.workspace_path}</Fact></div>
        <Fact label="When"><span title={`${schedule.cron}, ${timeZone}`}>{describeCron(schedule.cron)}</span></Fact>
        <Fact label="Next run">{schedule.next_run_at ? dayAndTime(schedule.next_run_at) : "Switched off"}</Fact>
        <Fact label="Model profile">{profileName(schedule, profiles)}</Fact>
        <Fact label="Limits">
          {`Stops after ${schedule.max_minutes} min. Missed times ${schedule.catch_up ? "run once later" : "are skipped"}.`}
        </Fact>
      </dl>
      <section className="flex flex-col gap-2" aria-labelledby="schedule-prompt">
        <h4 id="schedule-prompt" className="text-sm font-semibold">Prompt</h4>
        <p className="max-h-48 overflow-y-auto rounded-lg border bg-muted/40 p-3 text-sm break-words whitespace-pre-wrap">{schedule.prompt}</p>
      </section>
      <ScheduleHistory key={schedule.schedule_id} scheduleId={schedule.schedule_id} />
      {deleting ? (
        <DeleteConfirmModal
          title="Delete scheduled task"
          body={<>Delete <strong>{schedule.name}</strong> and its history? Its sessions stay, and you can still find them with the search.</>}
          onConfirm={async () => {
            await remove.mutateAsync(schedule.schedule_id);
            void navigate("/schedules", { replace: true });
          }}
          onClose={() => setDeleting(false)}
        />
      ) : null}
    </article>
  );
}
