import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { renderWithProviders } from "../../test/render";
import { InteractionSurface } from "./InteractionSurface";
import { numericColumns } from "./VisualParts";
import { parseVisual } from "./visualSchema";

it.each([
  [["12", "1,200", "-3.5"], true],
  [["$1.2K", "€ 300", "12%"], true],
  [["0:42", "12 ms"], false],
  [["120ms", "3.4 GB", "2x"], true],
  // Gaps do not decide, but a column of gaps is not a number either.
  [["12", "", "-"], true],
  [["-", ""], false],
  [["12", "n/a"], false],
  [["v1.2", "2026-05-14"], false],
])("tells whether %j is a column of numbers", (cells, numeric) => {
  expect(numericColumns(cells.map((cell) => [cell]), 1)).toEqual([numeric]);
});

it("lines numbers up on the right, under their header", () => {
  renderWithProviders(<InteractionSurface form={parseVisual(JSON.stringify({ title: "Report", fields: [
    { kind: "table", label: "Suites", headers: ["Suite", "Tests"], rows: [["API", "1,204"], ["Web", "88"]] },
  ] }))!} />);
  const table = within(screen.getByRole("table", { name: "Suites" }));
  expect(table.getByText("88")).toHaveClass("text-right", "tabular-nums");
  expect(table.getByText("Tests")).toHaveClass("text-right");
  expect(table.getByText("Suite")).not.toHaveClass("text-right");
});
