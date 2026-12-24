import { render } from "@testing-library/react";
import { DotMatrix } from "./dot-matrix";

function litCells(container: HTMLElement) {
  return Array.from(container.querySelectorAll("rect[data-lit]"), (cell) =>
    [Number(cell.getAttribute("x")), Number(cell.getAttribute("y"))]);
}

describe("DotMatrix", () => {
  it("draws two rows per line of half blocks, centered, and hides from assistive tech", () => {
    const { container, rerender } = render(<DotMatrix art={["█▀▄ ", "    ", "    ", "    ", "    "]} />);
    const [first] = litCells(container);
    const at = (column: number, row: number) => [first[0] + column * 10, first[1] + row * 10];

    expect(litCells(container)).toEqual([at(0, 0), at(1, 0), at(0, 1), at(2, 1)]);
    // Four columns sit in the middle of the 440-unit wide grid.
    expect(first[0] - 1 + 20).toBe(220);
    expect(container.querySelector("svg")).toHaveAttribute("aria-hidden", "true");

    rerender(<DotMatrix art={["    ", "    ", "    ", "    ", "   █"]} />);
    expect(litCells(container)).toEqual([at(3, 8), at(3, 9)]);
  });
});
