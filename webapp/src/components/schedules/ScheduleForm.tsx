import { useTranslation } from "react-i18next";
import { useDeferredValue, useId, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createSchedule, previewSchedule, updateSchedule } from "../../api";
import { fromSelectValueNullable, toSelectValue, EMPTY_SELECT_VALUE } from "../../lib/selectValues";
import type { ModelProfileView, Schedule } from "../../types";
import { BrowserConsentField } from "../shared/BrowserConsentField";
import { FieldHint } from "../shared/FieldHint";
import { Field, FieldDescription, FieldError, FieldLabel } from "../ui/field";
import { FormDialog } from "../ui/form-dialog";
import { Input } from "../ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../ui/select";
import { Switch } from "../ui/switch";
import { Textarea } from "../ui/textarea";
import {
  cronOf, dayAndTime, DEFAULT_TIMING, frequencies, timingOf, weekdays, type Frequency, type Timing,
} from "./scheduleTimes";

const NEW_SCHEDULE = { name: "", prompt: "", profile_id: null, cron: cronOf(DEFAULT_TIMING), allow_browser_use: false, catch_up: true, max_minutes: 60 };

type Props = {
  /** The task to change, or none for a new one. */
  schedule?: Schedule;
  currentWorkspace: string;
  workspaces: Record<string, string>;
  profiles: ModelProfileView[];
  onSaved: (schedule: Schedule) => void;
  onClose: () => void;
};

export function ScheduleForm({ schedule, currentWorkspace, workspaces, profiles, onSaved, onClose }: Props) {
  const { t: msg } = useTranslation("ui");
  const client = useQueryClient();
  const id = useId();
  const initial = schedule ?? NEW_SCHEDULE;
  const [workspace, setWorkspace] = useState(schedule?.workspace_key ?? currentWorkspace);
  const [name, setName] = useState(initial.name);
  const [prompt, setPrompt] = useState(initial.prompt);
  const [profileId, setProfileId] = useState(initial.profile_id);
  const [timing, setTiming] = useState(() => timingOf(initial.cron));
  const [allowBrowserUse, setAllowBrowserUse] = useState(initial.allow_browser_use);
  const [catchUp, setCatchUp] = useState(initial.catch_up);
  const [maxMinutes, setMaxMinutes] = useState(String(initial.max_minutes));
  const cron = cronOf(timing);

  const save = useMutation({
    mutationFn: () => {
      const payload = { name, prompt, cron, profile_id: profileId, allow_browser_use: allowBrowserUse, catch_up: catchUp, max_minutes: Number(maxMinutes) };
      return schedule ? updateSchedule(schedule.schedule_id, payload) : createSchedule({ ...payload, workspace_key: workspace });
    },
    onSuccess: async (saved) => {
      await client.invalidateQueries({ queryKey: ["schedules"] });
      onSaved(saved);
    },
  });

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    save.mutate();
  }

  return (
    <FormDialog
      open
      onOpenChange={(open) => {
        if (!open && !save.isPending) onClose();
      }}
      title={schedule ? msg("schedules.editScheduledTask") : msg("schedules.newScheduledTask")}
      description={msg("schedules.runsAPromptByItselfWhilePbi")}
      size="lg"
      onSubmit={handleSubmit}
      isPending={save.isPending}
      error={save.error?.message}
      primaryAction={{
        label: schedule ? msg("common.saveChanges") : msg("common.createTask"),
        pendingLabel: msg("common.saving"),
        disabled: !name.trim() || !prompt.trim() || !cron,
      }}
      onCancel={onClose}
    >
      <WorkspaceField id={`${id}-workspace`} schedule={schedule} current={currentWorkspace} workspaces={workspaces} value={workspace} onChange={setWorkspace} />
      <Field>
        <FieldLabel htmlFor={`${id}-name`}>{msg("common.name")}</FieldLabel>
        <Input id={`${id}-name`} value={name} maxLength={120} required autoFocus onChange={(event) => setName(event.target.value)} />
      </Field>
      <Field>
        <FieldLabel htmlFor={`${id}-prompt`}>{msg("common.prompt")}</FieldLabel>
        <Textarea
          id={`${id}-prompt`}
          value={prompt}
          required
          className="max-h-64 min-h-28"
          placeholder={msg("schedules.whatShouldTheAgentDoOnEach")}
          onChange={(event) => setPrompt(event.target.value)}
        />
        <FieldDescription>
          {prompt.trimStart().startsWith("/")
            ? msg("schedules.ifThisCommandNamesAModelProfile")
            : msg("schedules.nobodyCanAnswerQuestionsDuringARun")}
        </FieldDescription>
      </Field>
      <TimingFields id={id} timing={timing} cron={cron} onChange={(changes) => setTiming({ ...timing, ...changes })} />
      <ProfileField id={id} profiles={profiles} value={profileId} onChange={setProfileId} />
      <BrowserConsentField checked={allowBrowserUse} onChange={setAllowBrowserUse} />
      <Field orientation="horizontal">
        <FieldLabel htmlFor={`${id}-catch-up`} className="flex-1">{msg("schedules.runOnceLaterWhenATimeWas")}</FieldLabel>
        <Switch id={`${id}-catch-up`} checked={catchUp} onCheckedChange={setCatchUp} />
      </Field>
      <Field orientation="horizontal">
        <FieldLabel htmlFor={`${id}-limit`} className="flex-1">{msg("schedules.stopARunAfterMinutes")}</FieldLabel>
        <Input
          id={`${id}-limit`}
          type="number"
          min={1}
          max={1440}
          required
          className="w-24"
          value={maxMinutes}
          onChange={(event) => setMaxMinutes(event.target.value)}
        />
      </Field>
    </FormDialog>
  );
}

function WorkspaceField({ id, schedule, current, workspaces, value, onChange }: {
  id: string;
  schedule?: Schedule;
  current: string;
  workspaces: Record<string, string>;
  value: string;
  onChange: (value: string) => void;
}) {
  const { t: msg } = useTranslation("ui");
  const label = (key: string) => key === current ? msg("schedules.currentWorkspace", { name: workspaces[key] }) : workspaces[key];
  return (
    <Field>
      <FieldLabel htmlFor={id}>{msg("common.workspace")}</FieldLabel>
      {schedule ? (
        <Input id={id} value={schedule.workspace_path} readOnly />
      ) : (
        <Select value={value} onValueChange={onChange}>
          <SelectTrigger id={id} className="w-full" title={label(value)}>
            <SelectValue><span dir="rtl" className="truncate"><bdi dir="ltr">{label(value)}</bdi></span></SelectValue>
          </SelectTrigger>
          <SelectContent position="popper" className="w-(--radix-select-trigger-width)">
            {Object.keys(workspaces).map((key) => (
              <SelectItem key={key} value={key} className="break-all">{label(key)}</SelectItem>
            ))}
          </SelectContent>
        </Select>
      )}
    </Field>
  );
}

function TimingFields({ id, timing, cron, onChange }: {
  id: string;
  timing: Timing;
  cron: string;
  onChange: (changes: Partial<Timing>) => void;
}) {
  const { t: msg } = useTranslation("ui");
  const { frequency, hour, minute, weekday } = timing;
  const pad = (value: number) => String(value).padStart(2, "0");
  return (
    <Field>
      <FieldLabel htmlFor={`${id}-frequency`}>{msg("schedules.when")}</FieldLabel>
      <div className="flex flex-wrap items-center gap-2">
        <Select
          value={frequency}
          // The expression starts with the time that was chosen so far.
          onValueChange={(value) => onChange({ frequency: value as Frequency, cron })}
        >
          <SelectTrigger id={`${id}-frequency`} className="w-44"><SelectValue /></SelectTrigger>
          <SelectContent>
            {frequencies().map(({ value, label }) => <SelectItem key={value} value={value}>{label}</SelectItem>)}
          </SelectContent>
        </Select>
        {frequency === "weekly" ? (
          <Select value={String(weekday)} onValueChange={(value) => onChange({ weekday: Number(value) })}>
            <SelectTrigger aria-label={msg("schedules.dayOfTheWeek")} className="w-36"><SelectValue /></SelectTrigger>
            <SelectContent>
              {[1, 2, 3, 4, 5, 6, 0].map((day) => <SelectItem key={day} value={String(day)}>{weekdays()[day]}</SelectItem>)}
            </SelectContent>
          </Select>
        ) : null}
        {frequency === "custom" ? (
          <Input
            aria-label={msg("schedules.cronExpression")}
            className="min-w-48 flex-1"
            value={timing.cron}
            placeholder="0 9 * * 1-5"
            spellCheck={false}
            onChange={(event) => onChange({ cron: event.target.value })}
          />
        ) : frequency === "hourly" ? (
          <Input
            type="number"
            min={0}
            max={59}
            required
            aria-label={msg("schedules.minuteOfTheHour")}
            className="w-24"
            value={minute}
            onChange={(event) => onChange({ minute: Math.min(59, Math.max(0, Math.trunc(Number(event.target.value)))) })}
          />
        ) : (
          <Input
            type="time"
            required
            aria-label={msg("common.time")}
            className="w-32"
            value={`${pad(hour)}:${pad(minute)}`}
            onChange={(event) => {
              const [hours, minutes] = event.target.value.split(":").map(Number);
              if (Number.isInteger(hours) && Number.isInteger(minutes)) onChange({ hour: hours, minute: minutes });
            }}
          />
        )}
      </div>
      <NextRuns cron={cron} />
    </Field>
  );
}

function NextRuns({ cron }: { cron: string }) {
  const { t: msg } = useTranslation("ui");
  const settled = useDeferredValue(cron);
  const { data } = useQuery({
    queryKey: ["schedule-preview", settled],
    queryFn: () => previewSchedule(settled),
    enabled: settled !== "",
    placeholderData: (previous) => previous,
  });
  if (!data || !cron) return null;
  if (data.error) return <FieldError>{data.error}</FieldError>;
  return (
    <FieldDescription aria-live="polite">
      {msg("schedules.next")} {data.next_runs.map((moment) => dayAndTime(moment)).join(" · ")}. {msg("shared.timezone")} {data.time_zone}{msg("schedules.checkedEvery5Minutes")}
    </FieldDescription>
  );
}

function ProfileField({ id, profiles, value, onChange }: {
  id: string;
  profiles: ModelProfileView[];
  value: string | null;
  onChange: (value: string | null) => void;
}) {
  const { t: msg } = useTranslation("ui");
  const active = profiles.find((profile) => profile.is_active_default);
  const chosen = value === null ? active : profiles.find((profile) => profile.id === value);
  const tools = chosen?.resolved_runtime.allowed_tools;
  return (
    <Field>
      <div className="flex items-center gap-1">
        <FieldLabel htmlFor={`${id}-profile`}>{msg("common.modelProfile")}</FieldLabel>
        <FieldHint label={msg("common.modelProfile")}>
          {msg("schedules.nobodyApprovesWhatARunDoesThe")}
        </FieldHint>
      </div>
      <Select value={toSelectValue(value)} onValueChange={(next) => onChange(fromSelectValueNullable(next))}>
        <SelectTrigger id={`${id}-profile`} className="w-full"><SelectValue /></SelectTrigger>
        <SelectContent>
          <SelectItem value={EMPTY_SELECT_VALUE}>{active ? msg("schedules.activeOneAtEachRunNow", { value0: active.name }) : msg("schedules.activeOneAtEachRun")}</SelectItem>
          {profiles.map((profile) => <SelectItem key={profile.id} value={profile.id}>{profile.name}</SelectItem>)}
          {value !== null && !chosen ? <SelectItem value={value} disabled>{msg("schedules.deleted", { value0: value })}</SelectItem> : null}
        </SelectContent>
      </Select>
      {chosen ? (
        <FieldDescription>
          {tools == null ? msg("schedules.canUseAllToolsIncludingTheShell") : tools.length === 0 ? msg("schedules.usesNoTools") : msg("schedules.canUse", { value0: tools.join(", ") })}
        </FieldDescription>
      ) : null}
    </Field>
  );
}
