import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createRef } from "react";
import { prompt, render, reply, setupSessionTimeline, timeline } from "./SessionTimeline.setup";
import type { TranscriptControl } from "./TimelineNavigation";

setupSessionTimeline();

beforeEach(() => {
  // The test DOM does no layout.
  Range.prototype.getBoundingClientRect = () => new DOMRect();
});

it("steps through the matches, follows new messages and hands the focus back", async () => {
  const user = userEvent.setup();
  const control = createRef<TranscriptControl>();
  const onClose = vi.fn();
  const items = [prompt("Compare hosting"), reply("Hosting costs vary.")];
  const { rerender } = render(timeline(items, { controlRef: control }));
  expect(control.current?.turns.map((turn) => turn.prompt?.content)).toEqual(["Compare hosting"]);

  act(() => control.current?.find(onClose));
  const field = screen.getByRole("textbox", { name: "Find in chat" });
  expect(field).toHaveFocus();
  await user.type(field, "hosting");
  const status = screen.getByRole("status");
  expect(status).toHaveTextContent("1 of 2");
  await user.keyboard("{Enter}");
  expect(status).toHaveTextContent("2 of 2");
  await user.click(screen.getByRole("button", { name: "Next match" }));
  expect(status).toHaveTextContent("1 of 2");
  await user.type(field, "{Shift>}{Enter}{/Shift}");
  expect(status).toHaveTextContent("2 of 2");

  rerender(timeline([...items, prompt("Which hosting is best?")], { controlRef: control }));
  await waitFor(() => expect(status).toHaveTextContent("2 of 3"));

  await user.type(field, "!");
  expect(status).toHaveTextContent("No matches");
  await user.keyboard("{Escape}");
  expect(onClose).toHaveBeenCalledOnce();
  expect(screen.queryByRole("textbox", { name: "Find in chat" })).not.toBeInTheDocument();
});

it("marks more matches than one call can take", async () => {
  const marked = new Map<string, Set<Range>>();
  vi.stubGlobal("Highlight", class extends Set<Range> {
    priority = 0;
    constructor(...ranges: Range[]) {
      if (ranges.length > 1) throw new RangeError("Maximum call stack size exceeded");
      super(ranges);
    }
  });
  vi.stubGlobal("CSS", { escape: (value: string) => value, highlights: marked });
  const user = userEvent.setup();
  const control = createRef<TranscriptControl>();
  const { unmount } = render(timeline([prompt("eee")], { controlRef: control }));
  act(() => control.current?.find(vi.fn()));
  await user.type(screen.getByRole("textbox", { name: "Find in chat" }), "e");
  expect(marked.get("find-matches")?.size).toBe(3);
  expect(marked.get("find-current")?.size).toBe(1);
  unmount();
  expect(marked.size).toBe(0);
  vi.unstubAllGlobals();
});
