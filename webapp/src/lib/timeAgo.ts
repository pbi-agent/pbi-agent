const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

/** How long ago something happened, in few words. After a week, the date. */
export function timeAgo(date: string, now = Date.now()): string {
  const time = new Date(date);
  const age = now - time.getTime();
  if (Number.isNaN(age)) return "";
  if (age < MINUTE) return "just now";
  if (age < HOUR) return `${Math.floor(age / MINUTE)} min ago`;
  if (age < DAY) return `${Math.floor(age / HOUR)} h ago`;
  if (age < 7 * DAY) return age < 2 * DAY ? "1 day ago" : `${Math.floor(age / DAY)} days ago`;
  const sameYear = time.getFullYear() === new Date(now).getFullYear();
  return time.toLocaleDateString("en-US", { month: "short", day: "numeric", year: sameYear ? undefined : "numeric" });
}
