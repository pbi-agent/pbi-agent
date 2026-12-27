import { locale } from "@/i18n/format";
import { msg } from "@/i18n";
/** The usual times, and the cron expressions behind them. */

export type Frequency = "hourly" | "daily" | "weekdays" | "weekly" | "custom";

export type Timing = {
  frequency: Frequency;
  hour: number;
  minute: number;
  /** 0 is Sunday. */
  weekday: number;
  /** The expression as typed. Counts only for `custom`. */
  cron: string;
};

export function frequencies(): { value: Frequency; label: string }[] {
  return [
    { value: "hourly", label: msg("schedules.everyHour") },
    { value: "daily", label: msg("schedules.everyDay") },
    { value: "weekdays", label: msg("schedules.mondayToFriday") },
    { value: "weekly", label: msg("schedules.everyWeek") },
    { value: "custom", label: msg("schedules.cronExpression") },
  ];
}

export const weekdays = () => [msg("schedules.sunday"), msg("schedules.monday"), msg("schedules.tuesday"), msg("schedules.wednesday"), msg("schedules.thursday"), msg("schedules.friday"), msg("schedules.saturday")];

export const DEFAULT_TIMING: Timing = { frequency: "weekdays", hour: 9, minute: 0, weekday: 1, cron: "0 9 * * 1-5" };

export function cronOf({ frequency, hour, minute, weekday, cron }: Timing): string {
  switch (frequency) {
    case "hourly": return `${minute} * * * *`;
    case "daily": return `${minute} ${hour} * * *`;
    case "weekdays": return `${minute} ${hour} * * 1-5`;
    case "weekly": return `${minute} ${hour} * * ${weekday}`;
    case "custom": return cron.trim();
  }
}

/** Reads an expression back into the simple choices, or keeps it as it is. */
export function timingOf(cron: string): Timing {
  const custom: Timing = { ...DEFAULT_TIMING, frequency: "custom", cron };
  const match = /^(\d{1,2}) (\d{1,2}|\*) \* \* (\*|[0-7]|1-5)$/.exec(cron.trim());
  if (!match) return custom;
  const minute = Number(match[1]);
  const [, , hourText, days] = match;
  if (hourText === "*") return days === "*" ? { ...custom, frequency: "hourly", minute } : custom;
  const time = { ...custom, minute, hour: Number(hourText) };
  if (days === "*") return { ...time, frequency: "daily" };
  if (days === "1-5") return { ...time, frequency: "weekdays" };
  return { ...time, frequency: "weekly", weekday: Number(days) % 7 };
}

function clockTime(date: Date): string {
  return date.toLocaleTimeString(locale(), { hour: "numeric", minute: "2-digit" });
}

export function describeCron(cron: string): string {
  const { frequency, hour, minute, weekday } = timingOf(cron);
  const time = clockTime(new Date(2000, 0, 1, hour, minute));
  switch (frequency) {
    case "hourly": return minute === 0 ? msg("schedules.everyHour") : msg("schedules.everyHourMinPast", { value0: minute });
    case "daily": return msg("schedules.everyDayAt", { value0: time });
    case "weekdays": return msg("schedules.mondayToFridayAt", { value0: time });
    case "weekly": return msg("schedules.sAt", { value0: weekdays()[weekday], value1: time });
    case "custom": return describeSteps(cron) ?? cron;
  }
}

/** Such as "Every 15 minutes". A step that does not fill the hour or the day evenly has no simple name. */
function describeSteps(cron: string): string | null {
  const [, minutes, hours] = /^(?:\*\/(\d+) \*|0 \*\/(\d+)) \* \* \*$/.exec(cron.trim()) ?? [];
  if (minutes && 60 % Number(minutes) === 0) return msg("schedules.everyMinutes", { value0: minutes });
  if (hours && 24 % Number(hours) === 0) return msg("schedules.everyHours", { value0: hours });
  return null;
}

/** Such as "Today, 09:00" or "Mon, Dec 28, 09:00". */
export function dayAndTime(moment: string, now = new Date()): string {
  const date = new Date(moment);
  const day = new Date(now);
  for (const [offset, name] of [[0, msg("common.today")], [1, msg("schedules.tomorrow")], [-1, msg("common.yesterday")]] as const) {
    day.setTime(now.getTime());
    day.setDate(now.getDate() + offset);
    if (day.toDateString() === date.toDateString()) return `${name}, ${clockTime(date)}`;
  }
  const label = date.toLocaleDateString(locale(), { weekday: "short", month: "short", day: "numeric" });
  return `${label}, ${clockTime(date)}`;
}

/** Such as "12 s", "2 min 10 s" or "1 h 5 min". */
export function duration(from: string, to: string): string {
  const seconds = Math.max(0, Math.round((Date.parse(to) - Date.parse(from)) / 1000));
  if (seconds < 60) return `${seconds} s`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return seconds % 60 ? `${minutes} min ${seconds % 60} s` : `${minutes} min`;
  return minutes % 60 ? `${Math.floor(minutes / 60)} h ${minutes % 60} min` : `${minutes / 60} h`;
}
