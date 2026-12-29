import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { inFrench } from "../../test/language";
import { renderWithProviders } from "../../test/render";
import type { TodoItem } from "./TodoPanel";
import { TodoStrip } from "./TodoStrip";

function renderStrip(lines: string[], working = false) {
  const onOpen = vi.fn();
  const statuses: Record<string, TodoItem["status"]> = { x: "done", " ": "pending", ">": "progress", "!": "blocked", "-": "dropped" };
  const items = lines.map(line => ({ text: line.slice(6), status: statuses[line[3]] }));
  const view = renderWithProviders(<TodoStrip items={items} working={working} onOpen={onOpen} />);
  return { ...view, onOpen };
}

const segments = () => within(screen.getByRole("toolbar", { name: "Todo steps" })).getAllByRole("button");
const strip = () => document.querySelector("[data-todo-strip]");

describe("TodoStrip", () => {
  it.each([
    ["the step in progress", ["- [x] One", "- [ ] Two", "- [!] Three", "- [>] Four"], "Four"],
    ["a blocked step when none is in progress", ["- [x] One", "- [ ] Two", "- [!] Three"], "Three"],
    ["the next step otherwise", ["- [x] One", "- [ ] Two", "- [ ] Three"], "Two"],
  ])("names %s", (_case, lines, name) => {
    renderStrip(lines);
    expect(screen.getByRole("button", { name: `Open Todo: ${name}` })).toHaveTextContent(name);
  });

  it("gives each step a segment, leaves out dropped ones, and opens the pressed item of the list", async () => {
    const { onOpen } = renderStrip(["- [x] One", "- [-] Old", "- [>] Use code in docs", "- [ ] Last"]);
    expect(segments().map((segment) => [segment.dataset.tone, segment.getAttribute("aria-label")])).toEqual([
      ["done", "Done: One"],
      ["progress", "In progress: Use code in docs"],
      ["pending", "Pending: Last"],
    ]);
    expect(screen.getByText("1/3")).toBeInTheDocument();
    await userEvent.click(segments()[2]);
    expect(onOpen).toHaveBeenLastCalledWith(3);
    await userEvent.click(screen.getByRole("button", { name: /^Open Todo/ }));
    expect(onOpen).toHaveBeenLastCalledWith(2);
  });

  it("tells about a step on hover, and moves with the arrow keys", async () => {
    const user = userEvent.setup();
    renderStrip(["- [x] One", "- [>] Two"]);
    await user.hover(segments()[1]);
    expect(await screen.findByRole("tooltip")).toHaveTextContent("Two2 of 2 · In progress");
    await user.unhover(segments()[1]);
    segments()[0].focus();
    await user.keyboard("{ArrowRight}");
    expect(segments()[1]).toHaveFocus();
  });

  it("shows the hint on a tap instead of opening the list", async () => {
    const { onOpen } = renderStrip(["- [x] One", "- [>] Two"]);
    const tap = new MouseEvent("click", { bubbles: true, cancelable: true });
    Object.defineProperty(tap, "pointerType", { value: "touch" });
    fireEvent(segments()[0], tap);
    expect(await screen.findByRole("tooltip")).toHaveTextContent("One1 of 2 · Done");
    expect(onOpen).not.toHaveBeenCalled();
  });

  it("keeps a finished list only until the agent stops", () => {
    const finished = ["- [x] One", "- [-] Old"];
    const { unmount } = renderStrip(finished, true);
    expect(screen.getByText("All steps done")).toBeInTheDocument();
    unmount();
    renderStrip(finished);
    expect(strip()).toBeNull();
  });

  it.each([[[]], [["- [-] Old"]]])("shows nothing without steps", (lines) => {
    renderStrip(lines, true);
    expect(strip()).toBeNull();
  });

  it("is translated, but leaves the steps as they are", async () => {
    renderStrip(["- [x] One", "- [>] Two"]);
    await inFrench(() => {
      expect(screen.getByRole("toolbar", { name: "Étapes de la liste de tâches" })).toBeInTheDocument();
      expect(screen.getByRole("button", { name: /^Ouvrir la liste de tâches\s: Two$/ })).toBeInTheDocument();
    });
  });
});
