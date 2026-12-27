import { cleanup, renderHook } from "@testing-library/react";
import type { PropsWithChildren } from "react";
import { MemoryRouter } from "react-router-dom";
import { parseSseEvent } from "../events";
import { resetNotificationPreferencesForTests, setNotificationPreferences } from "../lib/notificationPreferences";
import type { WebEventOf } from "../types";
import { useSessionNotifications } from "./useSessionNotifications";

const shown = vi.fn();
function tab(chat: string) {
  return renderHook(() => useSessionNotifications("test"), {
    wrapper: ({ children }: PropsWithChildren) => (
      <MemoryRouter initialEntries={[`/sessions/${chat}`]}>{children}</MemoryRouter>
    ),
  }).result.current;
}

function event(seq: number, prompt_id?: string): WebEventOf<"turn_activity"> {
  return {
    seq, type: "turn_activity", created_at: new Date().toISOString(),
    payload: { session_id: "a", live_session_id: "live", activity: prompt_id ? "input" : "completed", prompt_id },
  };
}

beforeEach(() => {
  vi.stubGlobal("Notification", class {
    static permission = "granted";
    constructor(title: string) { shown(title); }
  });
  vi.spyOn(document, "hasFocus").mockReturnValue(true);
  setNotificationPreferences({ desktopEnabled: true });
});
afterEach(() => {
  cleanup();
  shown.mockClear();
  resetNotificationPreferencesForTests();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it.each(["permission-browser", "permission-computer", "form-1", "ask-1"])("alerts for %s in another chat only once across streams", (id) => {
  const other = tab("b");
  const input = event(1, id);
  expect(parseSseEvent(JSON.stringify(input))).toEqual(input);
  other.activity(input);
  other.prompt("a", "live", id);
  expect(shown.mock.calls).toEqual([[id.startsWith("permission-") ? "pbi-agent needs approval" : "pbi-agent needs input"]]);
});

it("suppresses the viewed chat, not later turns after blur", () => {
  const current = tab("a");
  current.activity(event(1));
  current.activity(event(2, "form-1"));
  expect(shown).not.toHaveBeenCalled();
  vi.spyOn(document, "hasFocus").mockReturnValue(false);
  current.activity(event(3));
  current.activity(event(3));
  current.activity(event(4));
  expect(shown).toHaveBeenCalledTimes(2);
});

it("notifies for a background turn without a session subscription, leaving worker exit to lifecycle alerts", () => {
  const other = tab("b");
  const running = event(1);
  running.payload.activity = "running";
  other.activity(running);
  const ended = event(2);
  ended.payload.terminated = true;
  other.activity(ended);
  expect(shown).not.toHaveBeenCalled();
  other.activity(event(3));
  expect(shown.mock.calls).toEqual([["pbi-agent session finished"]]);
});

it("suppresses a chat viewed in another window and sends once across other tabs", async () => {
  const held = new Set<string>();
  const pending: Promise<void>[] = [];
  const locks = {
    query: () => ({ held: Array.from(held, (name) => ({ name })) }),
    request(name: string, options: { mode: string } | (() => Promise<void>), viewing?: () => Promise<void>) {
      if (viewing) {
        held.add(name);
        return viewing().finally(() => held.delete(name));
      }
      if (typeof options === "function") pending.push(options());
      return Promise.resolve();
    },
  };
  vi.stubGlobal("navigator", { locks });
  const first = tab("b");
  const second = tab("c");
  tab("a");
  first.activity(event(5));
  await Promise.all(pending);
  expect(shown).not.toHaveBeenCalled();
  vi.spyOn(document, "hasFocus").mockReturnValue(false);
  window.dispatchEvent(new Event("blur"));
  await Promise.resolve();
  first.activity(event(6));
  second.activity(event(6));
  await Promise.all(pending);
  expect(shown).toHaveBeenCalledTimes(1);
  localStorage.removeItem("pbi:notifications:test");
});
