import { locale } from "@/i18n/format";
import { msg } from "@/i18n";
const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

/** How long ago something happened, in few words. After a week, the date. */
export function timeAgo(date: string, now = Date.now()): string {
  const time = new Date(date);
  const age = now - time.getTime();
  if (Number.isNaN(age)) return "";
  if (age < MINUTE) return msg("other.justNow");
  if (age < HOUR) return msg("other.minAgo", { value0: Math.floor(age / MINUTE) });
  if (age < DAY) return msg("other.hAgo", { value0: Math.floor(age / HOUR) });
  if (age < 7 * DAY) return age < 2 * DAY ? msg("other.n1DayAgo") : msg("other.daysAgo", { value0: Math.floor(age / DAY) });
  const sameYear = time.getFullYear() === new Date(now).getFullYear();
  return time.toLocaleDateString(locale(), { month: "short", day: "numeric", year: sameYear ? undefined : "numeric" });
}
