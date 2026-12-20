import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import type { FormField, InteractionForm } from "../../api-types.generated";
import { isInteractionForm } from "../../events";
import { InteractionFormPanel } from "./InteractionFormPanel";
import { InteractionSurface } from "./InteractionSurface";

const kpi: FormField = { id: "kpi", kind: "kpi", label: "Revenue", default: "$2,500" };
const chart: FormField = { id: "sales", kind: "bar", label: "Sales", rows: [["Mon", "10"], ["Tue", "30"]] };

it.each(["line", "bar", "donut"] as const)("inspects a %s locally and toggles exact values", async (kind) => {
  const user = userEvent.setup();
  const form: InteractionForm = { mode: "display", title: "Report", fields: [{ ...chart, kind }] };
  expect(isInteractionForm(form)).toBe(true);
  render(<InteractionSurface form={form} />);
  const figure = screen.getByRole("figure", { name: `Sales ${kind} chart` });
  await user.click(screen.getByRole("button", { name: /Tue.*30/ }));
  expect(figure).toHaveTextContent("Tue: 30");
  if (kind === "donut") expect(figure).toHaveTextContent("75%");
  await user.click(screen.getByRole("button", { name: "Show data" }));
  expect(screen.getByRole("table", { name: "Sales" })).toHaveTextContent("Mon10Tue30");
  await user.click(screen.getByRole("button", { name: "Show chart" }));
  expect(figure).toHaveTextContent("Tue: 30");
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
      expect(screen.getByText("12")).toHaveClass("mt-1");
      expect(screen.getByText("1")).toHaveClass("-translate-y-full -mt-1");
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
  const plot = screen.getByRole("figure").querySelector("svg");
  expect(plot).not.toHaveAttribute("preserveAspectRatio", "none");
  expect(plot?.querySelectorAll("circle")).toHaveLength(2);
  expect(plot?.outerHTML).not.toMatch(/NaN|Infinity/);
  expect(isInteractionForm({ mode: "display", title: "Report", fields: [{ ...chart, kind: "donut", rows }] })).toBe(false);
});

it("distinguishes rising, falling, flat and missing KPI trends", () => {
  const form: InteractionForm = { mode: "display", title: "KPIs", fields: [
    kpi, { ...kpi, id: "users", label: "Users", default: 300, trend: 3 },
    { ...kpi, id: "cost", label: "Cost", default: "$9", trend: -2.5 },
    { ...kpi, id: "bugs", label: "Errors", default: 0, trend: 0 },
  ] };
  expect(isInteractionForm(form)).toBe(true);
  render(<InteractionSurface form={form} />);
  expect(screen.getByTitle("$2,500")).toHaveTextContent("$2.5K");
  expect(screen.getByText("Increase").parentElement).toHaveAttribute("data-variant", "success");
  expect(screen.getByText("Decrease").parentElement).toHaveAttribute("data-variant", "destructive");
  expect(screen.getByText("Unchanged").parentElement).toHaveAttribute("data-variant", "secondary");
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
  expect(screen.getByText("All categories")).toBeVisible();
  expect(screen.getByText("40")).toBeInTheDocument();
  await user.hover(tue);
  expect(screen.getByText("75%")).toBeInTheDocument();
  await user.unhover(tue);
  expect(screen.getByText("All categories")).toBeVisible();
  await user.click(tue);
  await user.unhover(tue);
  expect(tue).toHaveAttribute("aria-pressed", "true");
  await user.click(tue);
  expect(tue).toHaveAttribute("aria-pressed", "false");
  expect(screen.getByText("All categories")).toBeVisible();
});

it("compacts large values without changing free text or exact table data", async () => {
  const user = userEvent.setup();
  render(<InteractionSurface form={{ title: "Report", fields: [
    { ...kpi, default: 1500000 }, { ...kpi, id: "text", default: "1,500 users" },
    { ...chart, rows: [["Mon", "124500"], ["Tue", "1500"]] },
  ] }} />);
  expect(screen.getByText("1.5M")).toBeVisible();
  expect(screen.getByText("1,500 users")).toBeVisible();
  expect(screen.getByTitle("124500")).toHaveTextContent("124.5K");
  await user.click(screen.getByRole("button", { name: "Show data" }));
  expect(screen.getByRole("cell", { name: "124500" })).toBeVisible();
});
