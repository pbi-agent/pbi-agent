import { render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { isInteractionForm } from "../../events";
import { InteractionSurface } from "./InteractionSurface";
import { parseVisual } from "./visualSchema";

function visual(items: unknown[]) {
  return parseVisual(JSON.stringify({ title: "Plan", fields: [{ kind: "steps", label: "Release", items }] }));
}

it("shows step status, details and completed count", () => {
  const form = visual([
    { title: "Test", status: "done" }, { title: "Ship", status: "active", detail: "Uploading" },
    { title: "Verify", status: "failed" }, { title: "Announce", status: "pending" },
  ])!;
  expect(isInteractionForm(form)).toBe(true);
  render(<InteractionSurface form={form} />);
  const steps = within(screen.getByRole("region", { name: "Release" })).getAllByRole("listitem");
  expect(steps.map(step => step.textContent)).toEqual(["TestDone", "ShipIn progressUploading", "VerifyFailed", "AnnouncePending"]);
  expect(steps[1]).toHaveAttribute("aria-current", "step");
  expect(screen.getByText("1 of 4 done")).toBeVisible();
});

it("numbers a workflow without statuses and omits the count", () => {
  render(<InteractionSurface form={visual([{ title: "Load" }, { title: "Run" }])!} />);
  expect(screen.getAllByRole("listitem").map(step => step.textContent)).toEqual(["1Load", "2Run"]);
  expect(screen.queryByText(/done/)).toBeNull();
});

it.each([
  [[]], [[{ title: "A", status: "improvement" }]], [[{ title: " " }]], [[{ title: "A", extra: 1 }]],
  [Array(31).fill({ title: "A" })],
])("rejects invalid steps %#", items => {
  expect(visual(items)).toBeNull();
});
