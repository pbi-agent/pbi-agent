import { describe, expect, it } from "vitest";
import { cronOf, dayAndTime, DEFAULT_TIMING, describeCron, duration, timingOf } from "./scheduleTimes";

const NINE = new Date(2000, 0, 1, 9, 0).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });

describe("timing", () => {
  it.each([
    ["5 * * * *", { frequency: "hourly", minute: 5 }],
    ["30 7 * * *", { frequency: "daily", hour: 7, minute: 30 }],
    ["0 9 * * 1-5", { frequency: "weekdays", hour: 9, minute: 0 }],
    ["15 18 * * 3", { frequency: "weekly", hour: 18, minute: 15, weekday: 3 }],
  ])("reads %s and writes it back", (cron, expected) => {
    const timing = timingOf(cron);
    expect(timing).toMatchObject(expected);
    expect(cronOf(timing)).toBe(cron);
  });

  it.each(["0 9 1 * *", "@daily", "0 9,17 * * *", "5 * * * 1", "0 9 * * mon", "*/7 * * * *", "0 */5 * * *"])("keeps %s as an expression", (cron) => {
    expect(timingOf(cron).frequency).toBe("custom");
    expect(cronOf(timingOf(cron))).toBe(cron);
    expect(describeCron(cron)).toBe(cron);
  });

  it("starts with weekday mornings", () => {
    expect(cronOf(DEFAULT_TIMING)).toBe("0 9 * * 1-5");
  });

  it("says when in words", () => {
    expect(describeCron("0 * * * *")).toBe("Every hour");
    expect(describeCron("5 * * * *")).toBe("Every hour, 5 min past");
    expect(describeCron("*/15 * * * *")).toBe("Every 15 minutes");
    expect(describeCron("0 */2 * * *")).toBe("Every 2 hours");
    expect(describeCron("0 9 * * *")).toBe(`Every day at ${NINE}`);
    expect(describeCron("0 9 * * 1-5")).toBe(`Monday to Friday at ${NINE}`);
    expect(describeCron("0 9 * * 7")).toBe(`Sundays at ${NINE}`);
  });
});

describe("dates", () => {
  const now = new Date(2026, 11, 31, 23, 0);
  const at = (day: number, month = 11, year = 2026) => new Date(year, month, day, 9, 0).toISOString();

  it("names the days around today, also over new year", () => {
    expect(dayAndTime(at(31), now)).toBe(`Today, ${NINE}`);
    expect(dayAndTime(at(30), now)).toBe(`Yesterday, ${NINE}`);
    expect(dayAndTime(at(1, 0, 2027), now)).toBe(`Tomorrow, ${NINE}`);
    expect(dayAndTime(at(28), now)).toBe(`Mon, Dec 28, ${NINE}`);
  });

  it.each([[0.4, "0 s"], [12, "12 s"], [120, "2 min"], [130, "2 min 10 s"], [3600, "1 h"], [3900, "1 h 5 min"]])("shows %d s as %s", (seconds, text) => {
    const start = "2026-01-01T09:00:00+00:00";
    expect(duration(start, new Date(Date.parse(start) + seconds * 1000).toISOString())).toBe(text);
  });
});
