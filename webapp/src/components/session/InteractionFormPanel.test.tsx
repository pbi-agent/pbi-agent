import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";

import type { InteractionForm } from "../../api-types.generated";
import { isInteractionForm } from "../../events";
import { renderWithProviders as render } from "../../test/render";
import { InteractionSurface } from "./InteractionSurface";
import { InteractionFormPanel } from "./InteractionFormPanel";

const form: InteractionForm = {
  title: "Configure project",
  fields: [
    { id: "lang", kind: "single", label: "Language", options: ["Python", "TS"], default: "TS" },
    { id: "tests", kind: "multi", label: "Tests", options: ["Unit", "E2E"] },
    { id: "docs", kind: "toggle", label: "Docs", default: true },
    { id: "count", kind: "number", label: "Count" },
    { id: "name", kind: "text", label: "Name" },
    { id: "notes", kind: "textarea", label: "Notes", required: false },
  ],
};

it("requires a selection and preserves numeric zero and false in submitted values", async () => {
  const user = userEvent.setup();
  const respond = vi.fn();
  render(<InteractionFormPanel form={form} onRespond={respond} isSubmitting={false} />);
  expect(screen.getByRole("combobox")).toHaveTextContent("TS");
  await user.type(screen.getByLabelText("Count"), "0");
  await user.type(screen.getByLabelText("Name"), "Demo");
  await user.click(screen.getByRole("switch"));
  await user.click(screen.getByText("Continue"));
  expect(screen.getByRole("alert")).toHaveTextContent("Tests is required");
  expect(respond).not.toHaveBeenCalled();
  await user.click(screen.getByLabelText("Unit"));
  await user.click(screen.getByText("Continue"));
  expect(respond).toHaveBeenCalledWith({
    status: "submitted", values: { lang: "TS", tests: ["Unit"], docs: false, count: 0, name: "Demo" },
  });
});

it("cancels without sending draft answers", async () => {
  const user = userEvent.setup();
  const respond = vi.fn();
  render(<InteractionFormPanel form={form} onRespond={respond} isSubmitting={false} />);
  await user.type(screen.getByLabelText(/Notes/), "draft");
  await user.click(screen.getByText("Cancel"));
  expect(respond).toHaveBeenCalledWith({ status: "cancelled" });
});

it("combines display components with inputs without submitting report data", async () => {
  const respond = vi.fn();
  render(<InteractionFormPanel form={{ title: "Review", fields: [
    { id: "context", kind: "note", label: "Context", default: "Two modules changed" },
    { id: "test", kind: "toggle", label: "Test", default: true },
  ] }} onRespond={respond} isSubmitting={false} />);
  expect(screen.getByText("Two modules changed")).toBeVisible();
  await userEvent.click(screen.getByText("Continue"));
  expect(respond).toHaveBeenCalledWith({ status: "submitted", values: { test: true } });
});

it("selects visible rows without losing filtered defaults and submits IDs only", async () => {
  const respond = vi.fn();
  const user = userEvent.setup();
  render(<InteractionFormPanel form={{ title: "Review", fields: [
    { id: "fixes", kind: "table", selectable: true, label: "Findings", options: ["ID", "Severity"],
      rows: [["A", "High"], ["B", "Low"], ["C", "High"]], default: ["B"] },
  ] }} onRespond={respond} isSubmitting={false} />);
  const filter = screen.getByRole("searchbox");
  await user.type(filter, "high{enter}");
  expect(respond).not.toHaveBeenCalled();
  expect(screen.queryByText("B")).toBeNull();
  const bulk = screen.getByRole("checkbox", { name: /Select visible/ });
  await user.click(bulk);
  expect(screen.getByText("3 of 3 selected")).toBeVisible();
  await user.click(bulk);
  await user.click(screen.getByRole("checkbox", { name: "Select A" }));
  await user.click(screen.getByRole("button", { name: "Card view" }));
  expect(screen.getByRole("checkbox", { name: "Select A" })).toBeChecked();
  expect(screen.queryByText("B")).toBeNull();
  await user.clear(filter);
  expect(screen.getByRole("checkbox", { name: "Select B" })).toBeChecked();
  await user.click(screen.getByText("Continue"));
  expect(respond).toHaveBeenCalledWith({ status: "submitted", values: { fixes: ["A", "B"] } });
});

const cards: InteractionForm = {
  title: "Compare", fields: [{
    id: "db", kind: "cards", label: "Database", selectable: true, recommended: "local",
    rows: [["local", "SQLite", "Embedded"], ["server", "Postgres", "Concurrent"]],
  }],
};

it("distinguishes recommendations from selections and sends only the chosen ID", async () => {
  const user = userEvent.setup();
  const respond = vi.fn();
  render(<InteractionFormPanel form={cards} onRespond={respond} isSubmitting={false} />);
  expect(screen.getByRole("radio", { name: /SQLite.*Recommended/ })).not.toBeChecked();
  await user.click(screen.getByText("Continue"));
  expect(screen.getByRole("alert")).toHaveTextContent("Database is required");
  await user.click(screen.getByText("SQLite"));
  await user.keyboard("{ArrowRight}");
  expect(screen.getByRole("radio", { name: /Postgres/ })).toBeChecked();
  await user.click(screen.getByText("Continue"));
  expect(respond).toHaveBeenCalledWith({ status: "submitted", values: { db: "server" } });
});

it("allows clearing an optional default card", async () => {
  const user = userEvent.setup();
  const respond = vi.fn();
  const form = { ...cards, fields: [{ ...cards.fields[0], required: false, default: "server" }] };
  render(<InteractionFormPanel form={form} onRespond={respond} isSubmitting={false} />);
  expect(screen.getByRole("radio", { name: /Postgres/ })).toBeChecked();
  await user.click(screen.getByText("Clear selection"));
  await user.click(screen.getByText("Continue"));
  expect(respond).toHaveBeenCalledWith({ status: "submitted", values: {} });
});

it("renders display comparisons without answer controls and rejects selectable displays", () => {
  expect(isInteractionForm(cards)).toBe(true);
  expect(isInteractionForm({ ...cards, mode: "display" })).toBe(false);
  const form: InteractionForm = { ...cards, mode: "display", fields: [{ ...cards.fields[0], selectable: false }] };
  expect(isInteractionForm(form)).toBe(true);
  render(<InteractionSurface form={form} />);
  expect(screen.getByText("Recommended")).toBeVisible();
  expect(screen.getByText("Embedded")).toBeVisible();
  expect(screen.getByText("Postgres")).toBeVisible();
  expect(screen.queryByRole("radio")).toBeNull();
});

it("explains single and multiple choices but submits only option names", async () => {
  const user = userEvent.setup();
  const respond = vi.fn();
  const form: InteractionForm = { title: "Plan", fields: [
    { id: "db", kind: "single", label: "Database", options: ["SQLite", "Postgres"], descriptions: ["Embedded", "Concurrent"] },
    { id: "checks", kind: "multi", label: "Checks", options: ["Unit", "E2E"], descriptions: ["Fast", "Uses a browser"] },
  ] };
  expect(isInteractionForm(form)).toBe(true);
  expect(isInteractionForm({ ...form, fields: [{ ...form.fields[0], descriptions: ["Embedded"] }] })).toBe(false);
  render(<InteractionFormPanel form={form} onRespond={respond} isSubmitting={false} />);
  await user.click(screen.getByText("Continue"));
  expect(screen.getByRole("alert")).toHaveTextContent("Database is required");
  await user.click(screen.getByRole("radio", { name: /Postgres.*Concurrent/ }));
  const e2e = screen.getByRole("checkbox", { name: "E2E" });
  expect(e2e).toHaveAccessibleDescription("Uses a browser");
  await user.click(e2e);
  await user.click(screen.getByText("Continue"));
  expect(respond).toHaveBeenCalledWith({ status: "submitted", values: { db: "Postgres", checks: ["E2E"] } });
});

it("badges a recommended single choice without selecting it", async () => {
  const user = userEvent.setup();
  const respond = vi.fn();
  const form: InteractionForm = { title: "Scope", fields: [
    { id: "scope", kind: "single", label: "Scope", options: ["Only #517", "Everything"], recommended: "Only #517" },
  ] };
  expect(isInteractionForm(form)).toBe(true);
  render(<InteractionFormPanel form={form} onRespond={respond} isSubmitting={false} />);
  expect(screen.getByRole("radio", { name: /Only #517.*Recommended/ })).not.toBeChecked();
  await user.click(screen.getByRole("radio", { name: "Everything" }));
  await user.click(screen.getByText("Continue"));
  expect(respond).toHaveBeenCalledWith({ status: "submitted", values: { scope: "Everything" } });
});
