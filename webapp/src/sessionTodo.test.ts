import { expect, it } from "vitest";
import { createEmptySessionState } from "./store";
import { reduceSessionEvent } from "./sessionReducer";

it("applies transient steps without advancing the durable cursor or reviving stale lists", () => {
  const initial = { ...createEmptySessionState("session"), liveSessionId: "live", lastEventSeq: 13 };
  const event = (revision: number, live = "live") => ({
    type: "todo_updated" as const, seq: 0, created_at: "now",
    payload: { live_session_id: live, todo: { revision, enabled: true, current: true, items: [{ text: String(revision) }] } },
  });
  const { state } = reduceSessionEvent(initial, event(2));
  expect(state.lastEventSeq).toBe(13);
  expect(state.todo?.items?.[0].text).toBe("2");
  expect(reduceSessionEvent(state, event(1)).state.todo).toBe(state.todo);
  expect(reduceSessionEvent(state, event(3, "other")).applied).toBe(false);
});
