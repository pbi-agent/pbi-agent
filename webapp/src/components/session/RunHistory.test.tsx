import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithProviders } from "../../test/render";
import { fetchSessionRuns } from "../../api";
import { RunHistory } from "./RunHistory";
import type { RunSession } from "../../types";

vi.mock("../../api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api")>();
  return {
    ...actual,
    fetchSessionRuns: vi.fn(),
    fetchRunDetail: vi.fn(() => new Promise(() => {})),
  };
});

const mockFetchSessionRuns = vi.mocked(fetchSessionRuns);

function makeRun(overrides: Partial<RunSession>): RunSession {
  return {
    run_session_id: "run-1",
    session_id: "session-1",
    parent_run_session_id: null,
    agent_name: "Agent",
    agent_type: "agent",
    provider: "openai",
    provider_id: "openai-main",
    profile_id: null,
    model: "gpt-5.4",
    reasoning_effort: null,
    status: "completed",
    started_at: "2026-04-27T10:00:00Z",
    ended_at: "2026-04-27T10:00:01Z",
    total_duration_ms: 1000,
    input_tokens: 1,
    cached_input_tokens: 0,
    cache_write_tokens: 0,
    cache_write_1h_tokens: 0,
    output_tokens: 2,
    reasoning_tokens: 0,
    provider_total_tokens: 3,
    estimated_cost_usd: 0,
    total_tool_calls: 0,
    total_api_calls: 1,
    error_count: 0,
    metadata: null,
    ...overrides,
  };
}

describe("RunHistory", () => {
  beforeEach(() => {
    mockFetchSessionRuns.mockReset();
  });

  it("uses the context button as the trigger and opens run details on click", async () => {
    const user = userEvent.setup();
    mockFetchSessionRuns.mockResolvedValue([
      makeRun({ run_session_id: "run-1", model: "gpt-5.4" }),
    ]);

    renderWithProviders(
      <RunHistory sessionId="session-1" compactThreshold={200000} usage={null} />,
    );

    const trigger = await screen.findByRole("button", { name: /run history/i });
    expect(trigger).toHaveAccessibleName(/Context/);
    await user.hover(trigger);
    expect(screen.queryByText("No response usage yet")).not.toBeInTheDocument();
    await user.click(trigger);
    expect(await screen.findByText("No response usage yet")).toBeInTheDocument();
    await waitFor(() => expect(trigger).toHaveAttribute("aria-expanded", "true"));
    await user.click(await screen.findByRole("menuitem", { name: /Agent/ }));
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
  });

  it("refetches on open and shows newest run first with final status", async () => {
    const user = userEvent.setup();
    mockFetchSessionRuns
      .mockResolvedValueOnce([
        makeRun({
          run_session_id: "old-run",
          status: "running",
          started_at: "2026-04-27T10:00:00Z",
        }),
      ])
      .mockResolvedValueOnce([
        makeRun({
          run_session_id: "old-run",
          status: "completed",
          started_at: "2026-04-27T10:00:00Z",
        }),
        makeRun({
          run_session_id: "new-run",
          agent_name: "Newest",
          status: "completed",
          started_at: "2026-04-27T10:05:00Z",
        }),
      ]);

    renderWithProviders(
      <RunHistory sessionId="session-1" compactThreshold={null} usage={null} />,
    );

    const toggle = await screen.findByRole("button", { name: /run history/i });
    await user.click(toggle);
    await waitFor(() => expect(toggle).toHaveAttribute("aria-expanded", "true"));

    await waitFor(() => expect(mockFetchSessionRuns).toHaveBeenCalledTimes(2));
    await screen.findByText("Newest");

    const rows = screen.getAllByRole("menuitem");
    expect(rows.map((row) => row.textContent)).toEqual(["Newest1s$0.00", "Agent1s$0.00"]);
  });

  it("shows only agent, duration, and cost for completed runs", async () => {
    const user = userEvent.setup();
    mockFetchSessionRuns.mockResolvedValue([
      makeRun({ estimated_cost_usd: 0.8467, total_duration_ms: 65_000, error_count: 1 }),
    ]);

    renderWithProviders(
      <RunHistory sessionId="session-1" compactThreshold={null} usage={null} />,
    );
    await user.click(await screen.findByRole("button", { name: /run history/i }));

    expect((await screen.findByRole("menuitem")).textContent).toBe("Agent1m5s$0.85");
  });

  it.each([
    ["started", "Agentrunning"],
    ["waiting_for_input", "Agentneeds input"],
    ["failed", "Agentfailed1s<$0.01"],
    ["interrupted", "Agentinterrupted1s<$0.01"],
  ] as const)("highlights %s runs", async (status, text) => {
    const user = userEvent.setup();
    mockFetchSessionRuns.mockResolvedValue([makeRun({ status, estimated_cost_usd: 0.004 })]);

    renderWithProviders(
      <RunHistory sessionId="session-1" compactThreshold={null} usage={null} />,
    );
    await user.click(await screen.findByRole("button", { name: /run history/i }));

    expect((await screen.findByRole("menuitem")).textContent).toBe(text);
  });
});
