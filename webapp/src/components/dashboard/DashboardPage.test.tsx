import { inFrench } from "../../test/language";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fetchAllRuns, fetchDashboardStats, fetchRunFilterValues } from "../../api";
import { renderWithProviders } from "../../test/render";
import { DashboardPage } from "./DashboardPage";

vi.mock("../../api", () => ({
  fetchDashboardStats: vi.fn(),
  fetchAllRuns: vi.fn(),
  fetchRunFilterValues: vi.fn(),
}));

function Search() {
  return <output data-testid="search">{useLocation().search}</output>;
}

describe("Token usage dashboard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(fetchAllRuns).mockResolvedValue({ runs: [], total_count: 0 });
    vi.mocked(fetchRunFilterValues).mockResolvedValue({
      statuses: ["completed"],
      providers: ["openai"],
      models: ["alpha", "beta"],
    });
    vi.mocked(fetchDashboardStats).mockImplementation(({ start_date, end_date }) =>
      Promise.resolve({
        calls: [
          {
            call_group: "tool:shell",
            calls: 4,
            known: 4,
            failures: 1,
            affected: 1,
            last_failure: null,
            duration_ms: 200,
            avg_ms: 50,
            p95_ms: 100,
          },
          ...["chatgpt", "github_copilot"].map((provider) => ({
            call_group: `api:${provider}/example/alpha`,
            calls: 2,
            known: 2,
            failures: provider === "chatgpt" ? 1 : 0,
            affected: provider === "chatgpt" ? 1 : 0,
            last_failure: null,
            duration_ms: 5400000,
            avg_ms: 2700000,
            p95_ms: 2700000,
          })),
        ],
        overview: {
          p50_ms: 100,
          p90_ms: 200,
          p95_ms: 300,
          p99_ms: 400,
          total_sessions: 1,
          total_runs: 2,
          total_input_tokens: 120,
          total_output_tokens: 20,
          total_cached_tokens: 40,
          total_reasoning_tokens: 5,
          total_cost: 3,
          total_api_calls: 2,
          total_tool_calls: 1,
          total_errors: 0,
          avg_duration_ms: null,
          completed_runs: 2,
          failed_runs: 0,
        },
        breakdown: [],
        daily: [
          {
            date: String(start_date),
            tokens: 100,
            input_tokens: 90,
            output_tokens: 10,
            cached_tokens: 40,
            models: [
              { model: "alpha", tokens: 75 },
              { model: "beta", tokens: 25 },
            ],
            runs: 1,
            cost: 2,
            errors: 0,
          },
          {
            date: String(end_date).slice(0, 10),
            tokens: 40,
            input_tokens: 30,
            output_tokens: 10,
            cached_tokens: 0,
            models: [{ model: "beta", tokens: 40 }],
            runs: 1,
            cost: 1,
            errors: 0,
          },
        ],
      }),
    );
  });

  it("translates the mounted chart and keeps the selected filter in the URL", async () => {
    renderWithProviders(
      <>
        <DashboardPage />
        <Search />
      </>,
      { route: "/dashboard?tab=usage&model=alpha" },
    );
    const total = await screen.findByText("Total tokens");
    await inFrench(() => {
      expect(total).toHaveTextContent("Total des jetons");
      expect(screen.getByRole("button", { name: "90 j" })).toBeInTheDocument();
      expect(screen.getByRole("combobox", { name: "Filtre\u00a0: Modèle" })).toHaveTextContent("alpha");
      expect(screen.getByTestId("search")).toHaveTextContent("model=alpha");
    });
    expect(total).toHaveTextContent("Total tokens");
  });

  it("includes idle days in the cumulative chart without double-counting cached tokens", async () => {
    const user = userEvent.setup();
    renderWithProviders(<DashboardPage />, { route: "/dashboard?tab=usage" });
    expect((await screen.findByText("Total tokens")).nextElementSibling).toHaveTextContent("140");
    expect(screen.getByText("Runs").nextElementSibling).toHaveTextContent("2");
    expect(screen.getAllByRole("button", { name: /: 0 tokens/ })).toHaveLength(12);
    await user.click(screen.getByText("Cumulative"));
    await user.click(screen.getByRole("button", { name: /: 140 tokens/ }));
    expect(await screen.findByRole("tooltip")).toHaveTextContent("140 cumulative tokens");
    await user.keyboard("{ArrowLeft}");
    await waitFor(() => expect(screen.getByRole("tooltip")).toHaveTextContent("100 cumulative tokens"));
    expect(screen.getByRole("tooltip")).toHaveTextContent("This period: 0 tokens");
  });

  it("shows the hovered bar's exact model split, runs and cost", async () => {
    const user = userEvent.setup();
    renderWithProviders(<DashboardPage />, { route: "/dashboard?tab=usage" });
    const bar = await screen.findByRole("button", { name: /: 100 tokens/ });
    await user.hover(bar);
    const tip = await screen.findByRole("tooltip");
    expect(tip).toHaveTextContent("UTC");
    expect(tip).toHaveTextContent("100 tokens");
    expect(tip).toHaveTextContent(/alpha\s*75\s*75%/);
    expect(tip).toHaveTextContent(/1 run\s*\$2\.00/);
    await user.unhover(bar);
    await waitFor(() => expect(screen.queryByRole("tooltip")).not.toBeInTheDocument());
  });

  it("identifies cumulative type shares separately from period activity on keyboard focus", async () => {
    const user = userEvent.setup();
    renderWithProviders(<DashboardPage />, { route: "/dashboard?tab=usage" });
    await user.click(await screen.findByText("Token type"));
    await user.click(screen.getByText("Cumulative"));
    await user.tab();
    const tip = await screen.findByRole("tooltip");
    expect(tip).toHaveTextContent("140 cumulative tokens");
    expect(tip).toHaveTextContent(/Cache\s*40\s*28.6%/);
    expect(tip).toHaveTextContent(/This period: 40 tokens\s*1 run\s*\$1\.00/);
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
  });

  it("stacks by model and splits cache from input in both chart modes", async () => {
    const user = userEvent.setup();
    renderWithProviders(<DashboardPage />, { route: "/dashboard?tab=usage" });
    expect(
      await screen.findByRole("button", {
        name: /alpha: 75 \(75%\), beta: 25 \(25%\)/,
      }),
    ).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Tokens by model" })).toHaveTextContent(/alpha\s*75\s*53\.6%/);
    await user.click(screen.getByText("Token type"));
    expect(
      screen.getByRole("button", {
        name: /Uncached input: 50 \(50%\), Output: 10 \(10%\), Cache: 40 \(40%\)/,
      }),
    ).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Tokens by type" })).toHaveTextContent(
      /Uncached input\s*80\s*57\.1%/,
    );
    expect(screen.getByText("Output includes 5 reasoning tokens.")).toBeInTheDocument();
    await user.click(screen.getByText("Cumulative"));
    expect(
      screen.getByRole("button", {
        name: /140 tokens.*Uncached input: 80 .*Output: 20 .*Cache: 40/,
      }),
    ).toBeInTheDocument();
  });

  it("filters both views and clears the shared selections", async () => {
    const user = userEvent.setup();
    renderWithProviders(<DashboardPage />, { route: "/dashboard?tab=usage" });
    await screen.findByText("Total tokens");
    await user.click(screen.getByText("Token type"));
    for (const [key, value] of [
      ["Provider", "openai"],
      ["Model", "alpha"],
      ["Status", "completed"],
    ]) {
      await user.click(screen.getByRole("combobox", { name: `${key} filter` }));
      await user.click(await screen.findByRole("option", { name: value }));
    }
    const filters = { provider: "openai", model: "alpha", status: "completed" };
    expect(fetchDashboardStats).toHaveBeenLastCalledWith(expect.objectContaining(filters));
    await user.click(screen.getByRole("tab", { name: "Traces" }));
    expect(fetchAllRuns).toHaveBeenLastCalledWith(expect.objectContaining(filters));
    await user.click(screen.getByText("Clear filters"));
    expect(vi.mocked(fetchAllRuns).mock.lastCall?.[0].model).toBeUndefined();
    await user.click(screen.getByRole("tab", { name: "Usage & cost" }));
    expect(await screen.findByText("Token type")).toHaveAttribute("data-state", "on");
  });

  it("shares scope and dates with the separate tables and defers run requests", async () => {
    const user = userEvent.setup();
    renderWithProviders(<DashboardPage />, { route: "/dashboard?tab=usage" });
    await user.click(screen.getByText("90D"));
    await user.click(screen.getByText("Global"));
    expect(await screen.findByText("2-day totals")).toBeInTheDocument();
    expect(fetchAllRuns).not.toHaveBeenCalled();
    await user.click(screen.getByRole("tab", { name: "Traces" }));

    expect(await screen.findByText("All Runs")).toBeInTheDocument();
    const filters = vi.mocked(fetchDashboardStats).mock.lastCall?.[0];
    expect(filters?.scope).toBe("global");
    await waitFor(() => expect(fetchAllRuns).toHaveBeenCalledWith(expect.objectContaining(filters!)));
    expect(fetchRunFilterValues).toHaveBeenCalledWith(filters);
  });

  it("restores the whole view from the URL", async () => {
    renderWithProviders(<DashboardPage />, {
      route:
        "/dashboard?tab=data&scope=global&start=2026-01-01&end=2026-01-31&provider=openai&status=completed",
    });
    expect(await screen.findByText("All Runs")).toBeInTheDocument();
    expect(fetchDashboardStats).toHaveBeenCalledWith({
      start_date: "2026-01-01",
      end_date: "2026-01-31T23:59:59Z",
      scope: "global",
      provider: "openai",
      model: undefined,
      status: "completed",
    });
    expect(screen.getByRole("radio", { name: "Global" })).toBeChecked();
  });

  it("writes changes to the URL and leaves defaults out", async () => {
    const user = userEvent.setup();
    renderWithProviders(
      <>
        <DashboardPage />
        <Search />
      </>,
      { route: "/dashboard?tab=usage" },
    );
    await user.click(await screen.findByText("Token type"));
    await user.click(screen.getByText("Cumulative"));
    await user.click(screen.getByText("Global"));
    expect(screen.getByTestId("search")).toHaveTextContent(
      "?tab=usage&stack=type&mode=cumulative&scope=global",
    );
    await user.click(screen.getByText("Workspace"));
    await user.click(await screen.findByText("Model"));
    await user.click(screen.getByText("Daily"));
    expect(screen.getByTestId("search")).toHaveTextContent("?tab=usage");
  });

  it("rejects an invalid date from the URL without requesting stats", () => {
    renderWithProviders(<DashboardPage />, { route: "/dashboard?start=not-a-date" });
    expect(screen.getByRole("alert")).toHaveTextContent("valid date range");
    expect(fetchDashboardStats).not.toHaveBeenCalled();
  });

  it("does not request unbounded stats when a date is cleared", async () => {
    renderWithProviders(<DashboardPage />, { route: "/dashboard?tab=usage" });
    await screen.findByText("Total tokens");
    fireEvent.change(screen.getByLabelText("Start date"), {
      target: { value: "" },
    });
    expect(screen.getByRole("alert")).toHaveTextContent("valid date range");
    expect(fetchDashboardStats).toHaveBeenCalledTimes(1);
  });

  it("compares equal UTC windows and opens a day of matching traces", async () => {
    const user = userEvent.setup();
    renderWithProviders(<DashboardPage />, {
      route: "/dashboard?start=2026-01-01&end=2026-01-03&model=alpha",
    });
    expect(await screen.findByText("Completion rate")).toBeInTheDocument();
    expect(fetchDashboardStats).toHaveBeenCalledWith(
      expect.objectContaining({ start_date: "2025-12-29", end_date: "2025-12-31T23:59:59Z", model: "alpha" }),
    );
    expect(screen.getByText(/vs. previous period/)).toHaveTextContent("2025-12-29 – 2025-12-31");
    await user.click(screen.getByRole("button", { name: "Compare" }));
    expect(screen.queryByText(/vs. previous period/)).toBeNull();
    await user.click(screen.getByRole("button", { name: /2026-01-01 · Completed/ }));
    expect(fetchAllRuns).toHaveBeenCalledWith(
      expect.objectContaining({ start_date: "2026-01-01", end_date: "2026-01-01T23:59:59Z", model: "alpha" }),
    );
  });

  it("investigates failures without restricting the run status and searches within traces", async () => {
    const user = userEvent.setup();
    renderWithProviders(<DashboardPage />, { route: "/dashboard?tab=errors" });
    await user.click(await screen.findByRole("button", { name: "shell" }));
    expect(fetchAllRuns).toHaveBeenLastCalledWith(
      expect.objectContaining({ call_group: "tool:shell", failures_only: true, status: undefined }),
    );
    await user.type(screen.getByRole("searchbox"), "debug{Enter}");
    expect(fetchAllRuns).toHaveBeenLastCalledWith(
      expect.objectContaining({ call_group: "tool:shell", search: "debug" }),
    );
    await user.click(screen.getByRole("tab", { name: "Tools" }));
    await user.click(await screen.findByRole("button", { name: "shell" }));
    expect(fetchAllRuns).toHaveBeenLastCalledWith(
      expect.objectContaining({ call_group: "tool:shell", failures_only: false, search: undefined }),
    );
  });

  it("opens legacy performance links on Models with filters intact", async () => {
    renderWithProviders(<DashboardPage />, { route: "/dashboard?tab=performance&model=alpha" });
    expect(await screen.findByRole("table", { name: "Model API calls" })).toBeVisible();
    expect(screen.getByRole("tab", { name: "Models" })).toHaveAttribute("aria-selected", "true");
    expect(fetchDashboardStats).toHaveBeenCalledWith(expect.objectContaining({ model: "alpha", include_calls: true }));
  });

  it("combines spending and performance on Models and preserves model IDs in trace filters", async () => {
    const user = userEvent.setup();
    renderWithProviders(<DashboardPage />, { route: "/dashboard?tab=models" });
    const models = await screen.findByRole("table", { name: "Model API calls" });
    expect(screen.queryByRole("tab", { name: "Model performance" })).toBeNull();
    expect(screen.getByText("Estimated spend by model")).toBeVisible();
    expect(screen.getByText("Provider / Model Breakdown")).toBeVisible();
    expect(screen.getByText("Call volume")).toBeVisible();
    expect(screen.getByText("P95 latency by model")).toBeVisible();
    expect(screen.queryByRole("table", { name: "Tool executions" })).toBeNull();
    expect(screen.queryByText("Tool calls")).toBeNull();
    expect(screen.queryByText("Run duration")).toBeNull();
    expect(within(models).getAllByText("example/alpha")).toHaveLength(2);
    expect(models).toHaveTextContent("ChatGPT");
    expect(models).toHaveTextContent("GitHub Copilot");
    expect(models).not.toHaveTextContent("shell");
    expect(screen.getByText("4 calls · 3.0h total")).toBeInTheDocument();
    await user.click(within(models).getByRole("button", { name: "GitHub Copilot / example/alpha" }));
    expect(fetchAllRuns).toHaveBeenLastCalledWith(
      expect.objectContaining({ call_group: "api:github_copilot/example/alpha", failures_only: false }),
    );
    expect(screen.getByText(/GitHub Copilot \/ example\/alpha/)).toBeInTheDocument();
  });

  it("keeps localized tool purposes on Tools without model calls", async () => {
    renderWithProviders(<DashboardPage />, { route: "/dashboard?tab=tools" });
    const tools = await screen.findByRole("table", { name: "Tool executions" });
    expect(screen.queryByRole("table", { name: "Model API calls" })).toBeNull();
    expect(tools).toHaveTextContent("Run terminal commands");
    await inFrench(() => {
      expect(tools).toHaveTextContent("Exécuter des commandes dans le terminal");
    });
  });

  it("only shows failing model groups on Errors and limits traces to failed calls", async () => {
    const user = userEvent.setup();
    renderWithProviders(<DashboardPage />, { route: "/dashboard?tab=errors" });
    const models = await screen.findByRole("table", { name: "Model API calls" });
    expect(models).not.toHaveTextContent("GitHub Copilot");
    await user.click(within(models).getByRole("button", { name: "ChatGPT / example/alpha" }));
    expect(fetchAllRuns).toHaveBeenLastCalledWith(
      expect.objectContaining({ call_group: "api:chatgpt/example/alpha", failures_only: true }),
    );
  });
});
