import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithProviders } from "../../test/render";
import { RunHistory } from "./RunHistory";
import { UsageBar } from "./UsageBar";
import type { UsagePayload } from "../../types";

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
