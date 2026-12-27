import { screen } from "@testing-library/react";
import { Route, Routes } from "react-router-dom";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fetchAllRuns, fetchRunDetail } from "../../api";
import { renderWithProviders } from "../../test/render";
import type { AllRunsRun } from "../../types";
import { RunsTable } from "./RunsTable";

vi.mock("../../api", () => ({
  fetchAllRuns: vi.fn(),
  fetchRunDetail: vi.fn(),
}));

const fetchAllRunsMock = vi.mocked(fetchAllRuns);
function makeRun(overrides: Partial<AllRunsRun> = {}): AllRunsRun {
  return {
    run_session_id: "run-1",
    session_id: "session-1",
    parent_run_session_id: null,
    agent_name: "agent",
    agent_type: "default",
    provider: "openai",
    provider_id: "openai",
    profile_id: "default",
    model: "gpt-4.1",
    reasoning_effort: null,
    status: "started",
    started_at: "2026-05-13T12:00:00Z",
    ended_at: null,
    total_duration_ms: 1_200,
    input_tokens: 10,
    cached_input_tokens: 0,
    cache_write_tokens: 0,
    cache_write_1h_tokens: 0,
    output_tokens: 20,
    reasoning_tokens: 0,
    provider_total_tokens: 30,
    estimated_cost_usd: 0.01,
    total_tool_calls: 1,
    total_api_calls: 2,
    error_count: 0,
    metadata: {},
    session_title: "Dashboard run",
    can_open_session: true,
    ...overrides,
  };
}

describe("RunsTable", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    fetchAllRunsMock.mockResolvedValue({
      runs: [makeRun()],
      total_count: 1,
    });
  });

  it("uses the shared app status badge styling for run statuses", async () => {
    renderWithProviders(<RunsTable scope="workspace" />);

    const status = (await screen.findByText("started", { selector: "[data-slot='badge-label']" })).closest(
      "[data-slot='badge']",
    );

    expect(status).toHaveAttribute("data-variant", "running");
    expect(status).toHaveAttribute("data-size", "meta");
    expect(status?.closest("[data-run-id]")).toHaveAttribute("data-run-id", "run-1");
  });

  it("opens the linked session without triggering run details", async () => {
    const user = userEvent.setup();
    fetchAllRunsMock.mockResolvedValue({
      runs: [makeRun({ session_id: "session #1" })],
      total_count: 1,
    });
    renderWithProviders(
      <Routes>
        <Route path="/dashboard" element={<RunsTable scope="workspace" />} />
        <Route path="/sessions/:sessionId" element={<h1>Session page</h1>} />
      </Routes>,
      { route: "/dashboard" },
    );
    const link = await screen.findByRole("link", { name: "Open session: Dashboard run" });
    expect(link).toHaveAttribute("href", "/sessions/session%20%231");
    await user.click(link);
    expect(await screen.findByRole("heading", { name: "Session page" })).toBeVisible();
    expect(fetchRunDetail).not.toHaveBeenCalled();
  });

  it("links untitled sessions but skips unavailable sessions in global results", async () => {
    fetchAllRunsMock.mockResolvedValue({
      runs: [
        makeRun({ session_title: null }),
        makeRun({ run_session_id: "run-2", can_open_session: false }),
        makeRun({ run_session_id: "run-3", session_id: null }),
      ],
      total_count: 3,
    });
    renderWithProviders(<RunsTable scope="global" />);
    expect(await screen.findByRole("link", { name: "Open session: session-1" })).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /Open session:/ })).toHaveLength(1);
    expect(screen.getByRole("link", { name: "Analyze run: run-1" })).toHaveAttribute(
      "href",
      "/dashboard/runs/run-1?scope=global",
    );
  });

  it("sorts by token count and opens the scoped run detail", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchRunDetail).mockResolvedValue({ run: makeRun(), events: [], child_runs: [] });
    renderWithProviders(<RunsTable scope="global" />);
    await user.click(await screen.findByRole("button", { name: "In tokens" }));
    expect(fetchAllRunsMock).toHaveBeenLastCalledWith(
      expect.objectContaining({ sort_by: "input_tokens", sort_dir: "desc" }),
    );
    (await screen.findByRole("button", { name: "View run: Dashboard run" })).focus();
    await user.keyboard("{Enter}");
    expect(await screen.findByRole("dialog", { name: "Run Detail" })).toBeInTheDocument();
    expect(fetchRunDetail).toHaveBeenCalledWith("run-1", "global");
  });
});
