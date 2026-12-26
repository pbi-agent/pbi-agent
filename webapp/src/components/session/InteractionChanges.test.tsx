import { act, fireEvent, screen } from "@testing-library/react";
import { vi } from "vitest";
import type { FormField, InteractionForm } from "../../api-types.generated";
import { isInteractionForm } from "../../events";
import { renderWithProviders as render } from "../../test/render";
import { InteractionSurface } from "./InteractionSurface";

function report(field: FormField): InteractionForm {
  return { mode: "display", title: "Report", fields: [field] };
}

const changes: FormField = {
  id: "changes", label: "Timeline", kind: "changes", before_label: "Current", after_label: "Proposed",
  items: [
    { title: "Streaming", before: "Follow bottom", after: "Reserve space", status: "improvement", impact: "Less movement" },
    { title: "Filter", before: "Visible", status: "removed" },
    { title: "Badge", after: "Unread", status: "added" },
    { title: "Images", before: "Top", after: "Bottom" },
  ],
};
const preview: FormField = {
  id: "preview", label: "Scrolling", kind: "preview",
  rows: [["Send", "History\nPrompt", "Prompt\n"], ["Stream", "Response", "Prompt\nReply"]],
};

it("filters change impacts and supports one-sided states", () => {
  expect(isInteractionForm(report(changes))).toBe(true);
  render(<InteractionSurface form={report(changes)} />);
  expect(screen.getAllByText("Current")).toHaveLength(3);
  expect(screen.getAllByText("Proposed")).toHaveLength(3);
  fireEvent.click(screen.getByRole("button", { name: /Improvement/ }));
  expect(screen.getByText(/Less movement/)).toBeVisible();
  expect(screen.queryByText("Images")).toBeNull();
  // Pressing the active filter again brings everything back.
  fireEvent.click(screen.getByRole("button", { name: /Improvement/, pressed: true }));
  expect(screen.getByText("Unread")).toBeVisible();
  expect(screen.getByText("Images")).toBeVisible();
});

it("steps, replays and pauses paired frames without autoplay", async () => {
  vi.useFakeTimers();
  try {
    expect(isInteractionForm(report(preview))).toBe(true);
    render(<InteractionSurface form={report(preview)} />);
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByText("Reply")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Replay" }));
    fireEvent.click(screen.getByRole("button", { name: "Pause" }));
    await act(() => vi.advanceTimersByTime(2000));
    expect(screen.getByText("History")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Play" }));
    await act(() => vi.advanceTimersByTime(2000));
    expect(screen.getByRole("button", { name: "Replay" })).toBeVisible();
  } finally {
    vi.useRealTimers();
  }
});

it("rejects malformed replay payloads", () => {
  expect(isInteractionForm(report({ ...preview, rows: [["A"], ["B"]] }))).toBe(false);
  expect(isInteractionForm(report({ ...changes, items: [{ title: "Missing" }] }))).toBe(false);
  expect(isInteractionForm(report({ ...changes, presentation: "cards" }))).toBe(false);
});

it("filters large reports across view changes", () => {
  render(<InteractionSurface form={report({ id: "t", kind: "table", label: "Tasks", presentation: "cards",
    options: ["ID"], rows: Array.from({ length: 10 }, (_, i) => [`Task ${i}`]) })} />);
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "Task 2" } });
  fireEvent.click(screen.getByRole("button", { name: "Table view" }));
  expect(screen.getByText("Task 2")).toBeVisible();
  expect(screen.queryByText("Task 3")).toBeNull();
});
