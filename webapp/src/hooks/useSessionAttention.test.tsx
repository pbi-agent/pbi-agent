import { act, renderHook } from "@testing-library/react";
import type { PropsWithChildren } from "react";
import { MemoryRouter } from "react-router-dom";
import type { WebEventOf } from "../types";
import { useSessionAttention } from "./useSessionAttention";

function tab(workspace: string, chat: string) {
  return renderHook(() => useSessionAttention(workspace), {
    wrapper: ({ children }: PropsWithChildren) => (
      <MemoryRouter initialEntries={['/sessions/' + chat]}>{children}</MemoryRouter>
    ),
  }).result;
}

function completion(seq: number): WebEventOf<"turn_activity"> {
  return {
    seq,
    type: "turn_activity",
    created_at: new Date().toISOString(),
    payload: { session_id: "a", live_session_id: "live", activity: "completed" },
  };
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("shares views across workspace tabs before or after the completion event, not across turns", () => {
  const channels = new Set<TestChannel>();
  class TestChannel {
    onmessage?: (message: { data: unknown }) => void;
    constructor(readonly name: string) { channels.add(this); }
    close() { channels.delete(this); }
    postMessage(data: unknown) {
      for (const peer of channels) {
        if (peer !== this && peer.name === this.name) peer.onmessage?.({ data });
      }
    }
  }
  vi.stubGlobal("BroadcastChannel", TestChannel);
  const focus = vi.spyOn(document, "hasFocus").mockReturnValue(true);
  const other = tab("workspace", "b");
  const separate = tab("elsewhere", "b");
  const viewer = tab("workspace", "a");
  act(() => {
    viewer.current.onTurnActivity(completion(1));
    other.current.onTurnActivity(completion(1));
    separate.current.onTurnActivity(completion(1));
  });
  expect(other.current.unread.has("a")).toBe(false);
  expect(separate.current.unread.has("a")).toBe(true);

  act(() => { other.current.onTurnActivity(completion(2)); });
  expect(other.current.unread.has("a")).toBe(true);
  act(() => { window.dispatchEvent(new Event("focus")); });
  expect(other.current.unread.has("a")).toBe(true);
  act(() => { viewer.current.onTurnActivity(completion(2)); });
  expect(other.current.unread.has("a")).toBe(false);

  focus.mockReturnValue(false);
  act(() => {
    viewer.current.onTurnActivity(completion(3));
    other.current.onTurnActivity(completion(3));
  });
  expect(other.current.unread.has("a")).toBe(true);
  focus.mockReturnValue(true);
  act(() => { window.dispatchEvent(new Event("focus")); });
  expect(other.current.unread.has("a")).toBe(false);
});
