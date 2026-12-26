import { expect, it } from "vitest";
import { timeAgo } from "./timeAgo";

const NOW = Date.parse("2026-06-15T12:00:00Z");

it.each([
  ["2026-06-15T11:59:40Z", "just now"],
  ["2026-06-15T12:03:00Z", "just now"],
  ["2026-06-15T11:20:00Z", "40 min ago"],
  ["2026-06-15T07:00:00+02:00", "7 h ago"],
  ["2026-06-14T10:00:00Z", "1 day ago"],
  ["2026-06-10T12:00:00Z", "5 days ago"],
  ["2026-03-02T12:00:00Z", "Mar 2"],
  ["2025-03-02T12:00:00Z", "Mar 2, 2025"],
  ["nonsense", ""],
])("tells the age of %s", (date, text) => {
  expect(timeAgo(date, NOW)).toBe(text);
});
