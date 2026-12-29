import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { renderWithProviders } from "../../test/render";
import { TodoPanel, type TodoItem } from "./TodoPanel";

it("filters the session's structured steps and keeps dropped steps out of the total", async () => {
  const items: TodoItem[] = [
    { text: "One", status: "done" }, { text: "Two", status: "progress" },
    { text: "Three", status: "pending" }, { text: "Four", status: "blocked" },
    { text: "Five", status: "dropped" },
  ];
  renderWithProviders(<TodoPanel items={items} step={null} onStepShown={vi.fn()} />);
  const list = within(screen.getByRole("list"));
  expect(list.getAllByRole("listitem")).toHaveLength(5);
  expect(screen.getByText("1 of 4")).toBeVisible();
  const pending = screen.getByRole("button", { name: "1 pending" });
  await userEvent.click(pending);
  expect(list.getAllByRole("listitem")).toHaveLength(1);
  expect(list.getByText("Three")).toBeVisible();
  await userEvent.click(pending);
  expect(list.getByText("Five").closest("del")).not.toBeNull();
});
