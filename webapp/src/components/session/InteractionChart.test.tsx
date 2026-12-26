import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import type { FormField, InteractionForm } from "../../api-types.generated";
import { isInteractionForm } from "../../events";
import { renderWithProviders as render } from "../../test/render";
import { InteractionFormPanel } from "./InteractionFormPanel";
import { InteractionSurface } from "./InteractionSurface";

const kpi: FormField = { id: "kpi", kind: "kpi", label: "Revenue", default: "$2,500" };
const chart: FormField = { id: "sales", kind: "bar", label: "Sales", rows: [["Mon", "10"], ["Tue", "30"]] };

/** Position and size of a drawn bar, in percent of the plot. */
function barBox(bar: Element) {
  const style = (bar as HTMLElement).style;
  const top = parseFloat(style.getPropertyValue("--bar-top"));
  const height = parseFloat(style.getPropertyValue("--bar-height"));
  return { top, height, bottom: top + height };
}

it.each(["line", "bar", "donut"] as const)("inspects a %s locally and toggles exact values", async (kind) => {
  const user = userEvent.setup();
  const form: InteractionForm = { mode: "display", title: "Report", fields: [{ ...chart, kind }] };
  expect(isInteractionForm(form)).toBe(true);
  render(<InteractionSurface form={form} />);
  const figure = screen.getByRole("figure", { name: `Sales ${kind} chart` });
  await user.click(screen.getByRole("button", { name: /Tue.*30/ }));
  if (kind === "donut") expect(figure).toHaveTextContent("75%");
  else expect(within(figure).getByRole("tooltip")).toHaveTextContent("Tue30");
  await user.click(screen.getByRole("button", { name: "Show data" }));
  expect(screen.getByRole("table", { name: "Sales" })).toHaveTextContent("Mon10Tue30");
  await user.click(screen.getByRole("button", { name: "Show chart" }));
  expect(screen.getByRole("button", { name: /Tue.*30/ })).toBeVisible();
});

it("reads out a point under the pointer or focus and clears it afterwards", async () => {
  const user = userEvent.setup();
  render(<InteractionSurface form={{ title: "Report", fields: [{ ...chart, kind: "line" }] }} />);
  const figure = screen.getByRole("figure");
  const tue = screen.getByRole("button", { name: "Tue: 30" });
  await user.hover(tue);
  expect(within(figure).getByRole("tooltip")).toHaveTextContent("Tue30");
  expect(figure.querySelector("[data-crosshair]")).not.toBeNull();
  await user.unhover(figure);
  await user.hover(document.body);
  tue.focus();
  expect(await within(figure).findByRole("tooltip")).toHaveTextContent("Tue30");
  tue.blur();
  await waitFor(() => expect(within(figure).queryByRole("tooltip")).toBeNull());
  expect(figure.querySelector("[data-crosshair]")).toBeNull();
});

it("scrolls the readout to the inside of the plot at either end", async () => {
  const user = userEvent.setup();
  const rows = Array.from({ length: 10 }, (_, i) => [`Day ${i}`, String(i)]);
  render(<InteractionSurface form={{ title: "Report", fields: [{ ...chart, rows }] }} />);
  await user.click(screen.getByRole("button", { name: "Day 0: 0" }));
  expect(screen.getByRole("tooltip").style.getPropertyValue("--at")).toBe("5%");
  await user.click(screen.getByRole("button", { name: "Day 9: 9" }));
  expect(screen.getByRole("tooltip").style.getPropertyValue("--at")).toBe("95%");
});

it.each(["line", "bar"] as const)("fits intermediate %s categories as the plot grows", (kind) => {
  const rows = [["Mon", "50"], ["Tue", "12"], ["Wed", "1"]];
  let width = 60;
  const track = vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(() => width);
  const label = vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(24);
  const callbacks: (() => void)[] = [];
  vi.stubGlobal("ResizeObserver", class {
    constructor(callback: () => void) { callbacks.push(callback); }
    observe() {}
    disconnect() {}
  });
  try {
    const form: InteractionForm = { title: "Report", fields: [{ ...chart, kind, rows }] };
    render(<InteractionSurface form={form} />);
    expect(screen.getByText("Mon")).toBeVisible();
    expect(screen.getByText("Tue")).not.toBeVisible();
    expect(screen.getByText("Wed")).toBeVisible();
    width = 240;
    callbacks.forEach((resize) => resize());
    expect(screen.getByText("Tue")).toBeVisible();
    if (kind === "bar") {
      expect(screen.getByText("12")).toBeVisible();
    } else {
      expect(screen.queryByText("12")).toBeNull();
    }
  } finally {
    track.mockRestore();
    label.mockRestore();
    vi.unstubAllGlobals();
  }
});

it.each([["0", "0"], ["-5", "3.5"], ["-2", "-12"]])("scales signed and flat values %s, %s", (a, b) => {
  const rows = [["Mon", a], ["Tue", b]];
  render(<InteractionSurface form={{ title: "Report", fields: [{ ...chart, kind: "line", rows }] }} />);
  const plot = screen.getByRole("button", { name: `Mon: ${a}` }).parentElement?.parentElement?.querySelector("svg");
  expect(plot).not.toHaveAttribute("preserveAspectRatio", "none");
  expect(plot?.querySelectorAll("circle")).toHaveLength(2);
  expect(plot?.outerHTML).not.toMatch(/NaN|Infinity/);
  expect(isInteractionForm({ mode: "display", title: "Report", fields: [{ ...chart, kind: "donut", rows }] })).toBe(false);
});

it("fits line and bar axes to the data range", () => {
  const rows = [["W1", "300"], ["W2", "400"], ["W3", "500"]];
  const { unmount } = render(<InteractionSurface form={{ title: "Report", fields: [{ ...chart, kind: "line", rows }] }} />);
  const figure = screen.getByRole("figure");
  const circles = figure.querySelectorAll("circle");
  expect([...circles].map(circle => circle.getAttribute("cy"))).toEqual(["95%", "50%", "5%"]);
  expect(figure).toHaveTextContent("500300");
  expect(figure.querySelector("[data-zero]")).toBeNull();
  unmount();
  render(<InteractionSurface form={{ title: "Report", fields: [{ ...chart, kind: "bar", rows }] }} />);
  const bars = [...screen.getByRole("figure").querySelectorAll("[data-bar]")].map(barBox);
  expect(screen.getByRole("figure")).toHaveTextContent("500280");
  expect(bars[2].height).toBeCloseTo(78);
  expect(bars[0].height).toBeCloseTo(78 * 20 / 220);
  bars.forEach(({ bottom }) => expect(bottom).toBeCloseTo(89));
  expect(screen.getByRole("figure").querySelector("[data-zero]")).toBeNull();
});

it("draws negative bars down from a visible zero line", () => {
  const rows = [["Mon", "10"], ["Tue", "-10"]];
  render(<InteractionSurface form={{ title: "Report", fields: [{ ...chart, rows }] }} />);
  const figure = screen.getByRole("figure");
  const [up, down] = [...figure.querySelectorAll("[data-bar]")].map(barBox);
  expect(figure.querySelector("[data-zero]")).toHaveAttribute("y1", "50%");
  expect(up.bottom).toBeCloseTo(50);
  expect(down.top).toBeCloseTo(50);
  expect(down.height).toBeCloseTo(up.height);
  // Zero gets a tick of its own between the ends.
  expect(figure).toHaveTextContent("100-10");
});

it.each([
  ["up", 3, "good"], ["up", -3, "bad"], ["down", 3, "bad"], ["down", -3, "good"],
  ["down", 0, "neutral"], [undefined, 3, "neutral"], [undefined, -3, "neutral"],
] as const)("colors a KPI by its good direction (%s, %s)", (good_trend, trend, tone) => {
  const form: InteractionForm = { mode: "display", title: "KPIs", fields: [{ ...kpi, good_trend, trend }] };
  expect(isInteractionForm(form)).toBe(true);
  render(<InteractionSurface form={form} />);
  expect(screen.getByText(/^(Increase|Decrease|Unchanged)$/).parentElement).toHaveAttribute("data-tone", tone);
});

it("distinguishes rising, falling, flat and missing KPI trends", () => {
  const form: InteractionForm = { mode: "display", title: "KPIs", fields: [
    kpi, { ...kpi, id: "users", label: "Users", default: 300, trend: 3, good_trend: "up" },
    { ...kpi, id: "cost", label: "Cost", default: "$9", trend: -2.5, good_trend: "up" },
    { ...kpi, id: "bugs", label: "Errors", default: 0, trend: 0 },
  ] };
  expect(isInteractionForm(form)).toBe(true);
  render(<InteractionSurface form={form} />);
  expect(screen.getByTitle("$2,500")).toHaveTextContent("$2.5K");
  expect(screen.getByText("Increase").parentElement).toHaveAttribute("data-tone", "good");
  expect(screen.getByText("Decrease").parentElement).toHaveAttribute("data-tone", "bad");
  expect(screen.getByText("Unchanged").parentElement).toHaveAttribute("data-tone", "neutral");
  expect(screen.getByText("Increase").parentElement).toHaveTextContent("+3%");
  expect(screen.getByText("Decrease").parentElement).toHaveTextContent("-2.5%");
  expect(screen.getByText("Unchanged").parentElement).toHaveTextContent("0%");
});

it("keeps charts and KPIs out of answers and never submits on inspection", async () => {
  const user = userEvent.setup();
  const respond = vi.fn();
  const form: InteractionForm = { title: "Review", fields: [kpi, chart, { id: "ok", kind: "toggle", label: "Agree" }] };
  render(<InteractionFormPanel form={form} onRespond={respond} isSubmitting={false} />);
  await user.click(screen.getByRole("button", { name: "Show data" }));
  expect(respond).not.toHaveBeenCalled();
  await user.click(screen.getByText("Continue"));
  expect(respond).toHaveBeenCalledWith({ status: "submitted", values: { ok: false } });
});

it("previews donut shares, pins on click and toggles back to the total", async () => {
  const user = userEvent.setup();
  render(<InteractionSurface form={{ title: "Report", fields: [{ ...chart, kind: "donut" }] }} />);
  const tue = screen.getByRole("button", { name: /Tue.*30/ });
  expect(screen.getByText("Total").previousElementSibling).toHaveTextContent("40");
  await user.hover(tue);
  expect(screen.queryByText("Total")).toBeNull();
  expect(screen.getAllByText("75%")).toHaveLength(2);
  await user.unhover(tue);
  expect(screen.getByText("Total")).toBeVisible();
  await user.click(tue);
  await user.unhover(tue);
  expect(tue).toHaveAttribute("aria-pressed", "true");
  expect(screen.queryByText("Total")).toBeNull();
  await user.click(tue);
  await user.unhover(tue);
  expect(tue).toHaveAttribute("aria-pressed", "false");
  tue.blur();
  expect(await screen.findByText("Total")).toBeVisible();
});

it("compacts large values without changing free text or exact table data", async () => {
  const user = userEvent.setup();
  render(<InteractionSurface form={{ title: "Report", fields: [
    { ...kpi, default: 1500000 }, { ...kpi, id: "text", default: "1,500 users" },
    { ...chart, rows: [["Mon", "124500"], ["Tue", "1500"]] },
  ] }} />);
  expect(screen.getByText("1.5M")).toBeVisible();
  expect(screen.getByText("1,500 users")).toBeVisible();
  expect(screen.getByRole("figure")).toHaveTextContent("124.5K");
  await user.click(screen.getByRole("button", { name: "Show data" }));
  expect(screen.getByRole("cell", { name: "124500" })).toBeVisible();
});

it.each(["line", "bar"] as const)("compares two %s series on one scale and shows both exact values", async kind => {
  const user = userEvent.setup();
  const options = ["Actual", "Plan"];
  const rows = [["Mon", "10", "20"], ["Tue", "0", "-20.00"]];
  const field = { ...chart, kind, options, rows };
  const form: InteractionForm = { mode: "display", title: "Report", fields: [field] };
  expect(isInteractionForm(form)).toBe(true);
  render(<InteractionSurface form={form} />);
  const figure = screen.getByRole("figure");
  if (kind === "bar") {
    const [actual, plan] = figure.querySelectorAll<HTMLElement>("[data-bar]");
    expect(actual.dataset.bar).toBe("Actual");
    expect(actual.style.getPropertyValue("--bar-color")).not.toBe(plan.style.getPropertyValue("--bar-color"));
    expect(barBox(actual).height).toBeCloseTo(19.5);
    expect(barBox(plan).height).toBeCloseTo(39);
  } else {
    const [actual, plan] = figure.querySelectorAll("svg g");
    expect(actual.getAttribute("stroke")).not.toBe(plan.getAttribute("stroke"));
    expect(actual.querySelector("line")).toHaveAttribute("y1", "27.5%");
    expect(plan.querySelector("line")).toHaveAttribute("y1", "5%");
  }
  await user.click(screen.getByRole("button", { name: "Tue: Actual 0, Plan -20.00" }));
  expect(within(figure).getByRole("tooltip")).toHaveTextContent("Tue0Actual-20.00Plan");
  expect(screen.getByTitle("-20.00")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Show data" }));
  expect(screen.getByRole("table")).toHaveTextContent("LabelActualPlanMon1020Tue0-20.00");
});
