import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import type { InteractionForm } from "../../api-types.generated";
import { isInteractionForm } from "../../events";
import { InteractionFormPanel } from "./InteractionFormPanel";
import { InteractionSurface } from "./InteractionSurface";

const form: InteractionForm = {
  title: "Project", columns: 2, fields: [
    { id: "name", label: "Name", kind: "text", group: "Basics" },
    { id: "owner", label: "Owner", kind: "text", group: "Team" },
  ],
};

it.each(["tabs", "accordion"] as const)("reveals hidden errors and retains drafts across %s", async (layout) => {
  const user = userEvent.setup();
  const respond = vi.fn();
  const role = layout === "tabs" ? "tab" : "button";
  render(<InteractionFormPanel form={{ ...form, layout }} isSubmitting={false} onRespond={respond} />);
  await user.type(screen.getByLabelText("Name"), "Example");
  expect(screen.queryByRole("textbox", { name: "Owner" })).toBeNull();
  await user.click(screen.getByRole("button", { name: "Continue" }));
  expect(respond).not.toHaveBeenCalled();
  expect(screen.getByRole("alert")).toHaveTextContent("Owner is required");
  await waitFor(() => expect(screen.getByRole("textbox", { name: "Owner" })).toHaveFocus());
  await user.keyboard("Sam");
  await user.click(screen.getByRole(role, { name: layout === "tabs" ? "Basics" : "Team" }));
  expect(screen.getByLabelText("Name")).toHaveValue("Example");
  await user.click(screen.getByRole("button", { name: "Continue" }));
  expect(respond).toHaveBeenCalledWith({ status: "submitted", values: { name: "Example", owner: "Sam" } });
});

it("uses sections in first-seen order and validates live layouts", () => {
  const report: InteractionForm = { ...form, mode: "display", fields: form.fields.map((field) => ({ ...field, kind: "note", default: "Details" })) };
  expect(isInteractionForm(report)).toBe(true);
  expect(isInteractionForm({ ...report, columns: 4 })).toBe(false);
  expect(isInteractionForm({ ...report, fields: [report.fields[0], { ...report.fields[1], group: null }] })).toBe(false);
  render(<InteractionSurface form={report} />);
  const groups = screen.getAllByRole("group");
  expect(groups[0]).toHaveAccessibleName("Basics");
  expect(groups[1]).toHaveAccessibleName("Team");
});
