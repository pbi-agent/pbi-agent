import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithProviders } from "../../test/render";
import { fetchSessionContext } from "../../api";
import { RunHistory } from "./RunHistory";
import { UsageBar } from "./UsageBar";
import type { UsagePayload } from "../../types";

vi.mock("../../api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../api")>()),
  fetchSessionContext: vi.fn(),
  fetchSessionRuns: vi.fn(() => Promise.resolve([])),
}));

function makeUsage(overrides: Partial<UsagePayload> = {}): UsagePayload {
  return {
    input_tokens: 0,
    cached_input_tokens: 0,
    cache_write_tokens: 0,
    cache_write_1h_tokens: 0,
    output_tokens: 0,
    reasoning_tokens: 0,
    provider_total_tokens: 0,
    sub_agent_input_tokens: 0,
    sub_agent_output_tokens: 0,
    sub_agent_reasoning_tokens: 0,
    sub_agent_provider_total_tokens: 0,
    sub_agent_cost_usd: 0,
    context_tokens: 0,
    total_tokens: 0,
    estimated_cost_usd: 0,
    main_agent_total_tokens: 0,
    sub_agent_total_tokens: 0,
    model: "gpt-5.4",
    service_tier: "",
    ...overrides,
  };
}

describe("UsageBar", () => {
  it("draws the rounded context percentage and reveals token counts only on click", async () => {
    const user = userEvent.setup();
    renderWithProviders(
      <RunHistory
        sessionId={null}
        compactThreshold={128000}
        usage={makeUsage({
          context_tokens: 10700,
          input_tokens: 8400,
          output_tokens: 1300,
          reasoning_tokens: 980,
        })}
      />,
    );
    const button = screen.getByRole("button", { name: /8% context/ });
    expect(button.textContent).toBe("");
    expect(button.querySelector("circle:last-child")).toHaveAttribute("stroke-dasharray", "8 100");
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
    await user.hover(button);
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
    await user.click(button);
    const progress = await screen.findByRole("progressbar", { name: "Context used" });
    expect(progress).toHaveAttribute("aria-valuenow", "8");
    expect(screen.getByText("10.7k / 128k")).toBeInTheDocument();
    expect(progress).toHaveClass("h-2");
    expect(progress.closest('[role="menu"]')).not.toBeNull();
    expect(screen.queryByText("Runs")).not.toBeInTheDocument();
    expect(screen.getByText("Input").nextElementSibling).toHaveTextContent("8.4k");
    expect(screen.getByText("Output").nextElementSibling).toHaveTextContent("1.3k");
    expect(screen.getByText("Reasoning").nextElementSibling).toHaveTextContent("980");
  });

  it("summarizes context in a tooltip that gives way to the menu", async () => {
    const user = userEvent.setup();
    renderWithProviders(
      <RunHistory sessionId={null} compactThreshold={128000} usage={makeUsage({ context_tokens: 10700 })} />,
    );
    const button = screen.getByRole("button");
    await user.hover(button);
    const tooltip = await screen.findByRole("tooltip");
    expect(tooltip).toHaveTextContent("8% context");
    expect(tooltip).toHaveTextContent("10.7k / 128k");
    expect(tooltip).toHaveTextContent("Free before compaction117.3k91.6%");
    expect(tooltip).not.toHaveTextContent("Messages");
    await user.click(button);
    expect(await screen.findByRole("menu")).toBeInTheDocument();
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    expect(button).toHaveFocus();
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
  });

  it("breaks the context down in the tooltip", async () => {
    vi.mocked(fetchSessionContext).mockResolvedValue([
      { kind: "tools", tokens: 2000, count: 7 },
      { kind: "system_prompt", tokens: 1000, count: null },
    ]);
    const user = userEvent.setup();
    renderWithProviders(
      <RunHistory sessionId="session-1" compactThreshold={100000} usage={makeUsage({ context_tokens: 10000 })} />,
    );
    expect(fetchSessionContext).not.toHaveBeenCalled();
    await user.hover(screen.getByRole("button"));
    const tooltip = await screen.findByRole("tooltip");
    await waitFor(() => expect(tooltip).toHaveTextContent("Messages7k7.0%"));
    expect(tooltip).toHaveTextContent("Built-in tools (7)2k2.0%");
    expect(tooltip).toHaveTextContent("System prompt1k1.0%");
    expect(tooltip).toHaveTextContent("Free before compaction90k90.0%");
    expect(tooltip).toHaveTextContent("Breakdown is estimated");
  });

  it("shows only the total when the parts do not fit in it", async () => {
    vi.mocked(fetchSessionContext).mockResolvedValue([{ kind: "tools", tokens: 2000, count: 7 }]);
    const user = userEvent.setup();
    const { queryClient } = renderWithProviders(
      <RunHistory sessionId="session-1" compactThreshold={100000} usage={makeUsage({ context_tokens: 500 })} />,
    );
    await user.hover(screen.getByRole("button"));
    const tooltip = await screen.findByRole("tooltip");
    await waitFor(() => expect(queryClient.getQueryData(["session-context", "session-1"])).toBeDefined());
    expect(tooltip).toHaveTextContent("Free before compaction");
    expect(tooltip).not.toHaveTextContent("Built-in tools");
  });

  it("explains missing usage in the tooltip", async () => {
    const user = userEvent.setup();
    renderWithProviders(<RunHistory sessionId={null} compactThreshold={1000} usage={null} />);
    await user.hover(screen.getByRole("button"));
    expect(await screen.findByRole("tooltip")).toHaveTextContent("No response usage yet");
  });

  it.each([
    [0, "8.4k"],
    [6300, "75% cached8.4k"],
    [8399, "99% cached8.4k"],
  ])("shows the cached share of input (%i cached)", async (cached_input_tokens, text) => {
    const user = userEvent.setup();
    renderWithProviders(
      <RunHistory
        sessionId={null}
        compactThreshold={128000}
        usage={makeUsage({ context_tokens: 10700, input_tokens: 8400, cached_input_tokens })}
      />,
    );
    await user.click(screen.getByRole("button"));
    expect((await screen.findByText("Input")).nextElementSibling?.textContent).toBe(text);
  });

  it("updates its color as the remaining context changes", () => {
    const bar = (context_tokens: number) => (
      <UsageBar compactThreshold={1000} usage={makeUsage({ context_tokens })} />
    );
    const { rerender } = renderWithProviders(bar(590));
    const meter = screen.getByRole("button").querySelector('[data-slot="context-ring"]');
    expect(meter).toHaveAttribute("data-tone", "success");
    for (const [used, tone] of [
      [600, "warning"],
      [840, "warning"],
      [850, "danger"],
      [1250, "danger"],
      [100, "success"],
    ] as const) {
      rerender(bar(used));
      expect(meter).toHaveAttribute("data-tone", tone);
    }
  });

  it("clamps the ring but preserves over-limit usage when opened by keyboard", async () => {
    const user = userEvent.setup();
    renderWithProviders(
      <RunHistory sessionId={null} compactThreshold={1000} usage={makeUsage({ context_tokens: 1250 })} />,
    );
    await user.tab();
    expect(screen.getByRole("button", { name: /125% context/ }).querySelector("circle:last-child")).toHaveAttribute("stroke-dasharray", "100 100");
    await user.keyboard("{Enter}");
    expect(await screen.findByRole("progressbar")).toHaveAttribute("aria-valuenow", "100");
    expect(screen.getByText("1.3k / 1k")).toHaveAttribute("title", "1,250 / 1,000 tokens before compaction");
  });

  it.each([
    [null, 1000, "No response usage yet"],
    [makeUsage(), 1000, "No response usage yet"],
    [makeUsage({ context_tokens: 500 }), 0, "Compaction threshold unavailable"],
  ] as const)("avoids misleading percentages when data is missing (%#)", async (usage, limit, message) => {
    const user = userEvent.setup();
    renderWithProviders(<RunHistory sessionId={null} compactThreshold={limit} usage={usage} />);
    const trigger = screen.getByRole("button");
    expect(trigger.textContent).toBe("");
    expect(trigger.querySelector("circle:last-child")).toHaveAttribute("stroke-dasharray", "0 100");
    await user.click(trigger);
    expect(await screen.findByText(message)).toBeInTheDocument();
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  });
});
