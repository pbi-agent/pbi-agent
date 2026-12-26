import { afterEach, describe, expect, it, vi } from "vitest";
import { fitRow } from "./fitRow";

/** A row whose first part gets 40 narrower with every step, next to one that keeps its width. */
function rowWith(room: () => number) {
  const row = document.createElement("div");
  row.innerHTML = '<div data-part="names"></div><div data-part="fixed"></div>';
  vi.spyOn(row, "clientWidth", "get").mockImplementation(room);
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
    const steps = row.dataset.squeeze ? row.dataset.squeeze.split(" ").length : 0;
    return new DOMRect(0, 0, this.getAttribute("data-part") === "names" ? 400 - steps * 40 : 100, 24);
  });
  return row;
}

afterEach(() => vi.restoreAllMocks());

it.each([
  [600, ""],
  [500, ""],
  [499, "1"],
  [380, "1 2 3"],
  // Nothing more to give up: the names crop themselves then.
  [50, "1 2 3 4 5 6 7 8 9"],
])("gives up what it has to for a room of %i", (room, squeezed) => {
  const row = rowWith(() => room);
  fitRow(row);
  expect(row).toHaveAttribute("data-squeeze", squeezed);
  expect(row).not.toHaveAttribute("data-measuring");
});

it("counts parts that fold away as what they are going to be", () => {
  const row = rowWith(() => 560);
  row.insertAdjacentHTML("beforeend", '<div data-slot="status-fold" data-shown=""><div></div></div>');
  const fold = row.lastElementChild;
  vi.spyOn(fold?.firstElementChild as Element, "scrollWidth", "get").mockReturnValue(100);
  fitRow(row);
  expect(row).toHaveAttribute("data-squeeze", "1");
});

it("looks again when the content or a fold changes, until it is gone", async () => {
  let room = 500;
  const row = rowWith(() => room);
  const stop = fitRow(row);
  room = 460;
  row.firstElementChild?.append("a longer name");
  await vi.waitFor(() => expect(row).toHaveAttribute("data-squeeze", "1"));
  room = 420;
  row.firstElementChild?.setAttribute("data-shown", "");
  await vi.waitFor(() => expect(row).toHaveAttribute("data-squeeze", "1 2"));
  stop?.();
  room = 900;
  row.firstElementChild?.append("more");
  await Promise.resolve();
  expect(row).toHaveAttribute("data-squeeze", "1 2");
});

it("leaves a row alone that is not on screen", () => {
  const row = rowWith(() => 0);
  fitRow(row);
  expect(row).not.toHaveAttribute("data-squeeze");
});

describe("names", () => {
  /** Two names that want 200 and 100, may be 100 and 50 short, and a room for them. */
  function crops(room: number) {
    const row = document.createElement("div");
    row.innerHTML = '<div data-crop="branch"></div><div data-crop="profile"></div>';
    vi.spyOn(row, "clientWidth", "get").mockReturnValue(room);
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
      const full = this.getAttribute("data-crop") === "branch" ? 200 : 100;
      return new DOMRect(0, 0, row.hasAttribute("data-uncropped") || !row.dataset.squeeze ? full : full / 2, 24);
    });
    fitRow(row);
    return ["branch", "profile"].map((name) => row.style.getPropertyValue(`--crop-${name}`));
  }

  it.each([
    ["stay whole when there is room", 400, ["201.0px", "101.0px"]],
    ["share what is left", 225, ["150.0px", "75.0px"]],
    ["share what is missing", 120, ["80.0px", "40.0px"]],
  ])("%s", (_, room, widths) => {
    expect(crops(room)).toEqual(widths);
  });

  it("never rounds a name down", () => {
    const row = document.createElement("div");
    row.innerHTML = '<div data-crop="workspace"></div><div data-crop="branch"></div>';
    vi.spyOn(row, "clientWidth", "get").mockReturnValue(200);
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
      if (this.getAttribute("data-crop") === "workspace") return new DOMRect(0, 0, 80.64, 24);
      return new DOMRect(0, 0, row.hasAttribute("data-uncropped") || !row.dataset.squeeze ? 200 : 100, 24);
    });
    fitRow(row);
    expect(row.style.getPropertyValue("--crop-workspace")).toBe("80.7px");
  });
});
