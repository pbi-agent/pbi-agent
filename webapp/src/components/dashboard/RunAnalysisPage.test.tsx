import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { fetchRunDetail, fetchRunEvent } from "../../api";
import { renderWithProviders } from "../../test/render";
import { makeRun, makeEvent, withPayloads } from "../session/runDetail.fixtures";
import RunAnalysisPage from "./RunAnalysisPage";

vi.mock("../../api", () => ({ fetchRunDetail: vi.fn(), fetchRunEvent: vi.fn() }));
function mount(query = "") {
  renderWithProviders(
    <Routes>
      <Route path="/dashboard/runs/:runId" element={<RunAnalysisPage />} />
    </Routes>,
    { route: `/dashboard/runs/run-1${query}` },
  );
}
const shell = makeEvent({
  step_index: 2,
  event_type: "tool_call",
  tool_intent: "Verify table rendering",
  tool_name: "shell",
  has_payload: true,
  success: false,
});
beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(fetchRunDetail).mockResolvedValue({
    session_title: "Test the dashboard",
    can_open_session: true,
    run: makeRun({ agent_type: "session_turn" }),
    child_runs: [],
    events: [
      makeEvent({
        event_type: "model_call",
        url: "https://example.org/responses",
        prompt_tokens: 1200,
        completion_tokens: 40,
        estimated_cost_usd: 0.0123,
        cached_input_tokens: 1000,
        has_payload: true,
      }),
      shell,
      { ...shell, step_index: 3, repeat_of: 2, success: true },
      makeEvent({
        event_type: "tool_call",
        step_index: 4,
        tool_name: "browser_use",
        tool_action: "open",
        tool_target: "example.org",
      }),
    ],
  });
  vi.mocked(fetchRunEvent).mockResolvedValue(withPayloads(shell, { tool_output: "Assertion failed" }));
});
it("uses intent and inferred actions, filters failures and only requests selected payloads", async () => {
  const user = userEvent.setup();
  mount("?scope=global&model=alpha");
  expect(await screen.findByRole("heading", { name: "Test the dashboard" })).toBeVisible();
  expect(fetchRunDetail).toHaveBeenCalledWith("run-1", "global");
  expect(screen.getByRole("link", { name: "View in chat" })).toHaveAttribute(
    "href",
    "/sessions/session-1?run=run-1",
  );
  expect(screen.getByRole("link", { name: "Back to traces" })).toHaveAttribute(
    "href",
    "/dashboard?scope=global&model=alpha&tab=traces",
  );
  expect(screen.getByText("Open page · example.org")).toBeVisible();
  expect(screen.getByText("Input tokens per model call")).toBeVisible();
  expect(screen.queryByText("Run highlights")).toBeNull();
  expect(fetchRunEvent).not.toHaveBeenCalled();
  await user.click(screen.getByRole("button", { name: "Failed only" }));
  expect(screen.queryByText("Open page · example.org")).toBeNull();
  await user.click(screen.getByRole("button", { name: "Next failure" }));
  const inputs = screen.getByRole("button", { name: "Inputs and outputs", expanded: false });
  expect(fetchRunEvent).not.toHaveBeenCalled();
  await user.click(inputs);
  expect(await screen.findByText("Assertion failed")).toBeVisible();
  expect(fetchRunEvent).toHaveBeenCalledWith("run-1", 2, "global");
  expect(screen.getByText("Recorded intent")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "#3" }));
  expect(fetchRunEvent).toHaveBeenCalledTimes(1);
  await user.click(screen.getByRole("button", { name: "Inputs and outputs", expanded: false }));
  await waitFor(() => expect(fetchRunEvent).toHaveBeenCalledWith("run-1", 3, "global"));
  expect(screen.getByRole("button", { name: "Failed only" })).toHaveAttribute("aria-pressed", "false");
});
it("restores a step, filters by intent and inspects a model bar without downloading its request", async () => {
  const user = userEvent.setup();
  mount("?step=4");
  expect(await screen.findByText("Inferred from tool arguments")).toBeVisible();
  await user.type(screen.getByRole("searchbox"), "verify");
  expect(screen.queryByText("Inferred from tool arguments")).toBeNull();
  expect(screen.getByText("Execution steps · 2")).toBeVisible();
  await user.click(screen.getByRole("button", { name: /Step 1 · 1,200 Tokens/ }));
  expect(screen.getAllByText("$0.0123")).toHaveLength(2);
  expect(screen.getByText("1,000")).toBeVisible();
  expect(screen.getByText("200")).toBeVisible();
  expect(fetchRunEvent).not.toHaveBeenCalled();
  await user.click(screen.getByRole("button", { name: "Request and response", expanded: false }));
  await waitFor(() => expect(fetchRunEvent).toHaveBeenCalledWith("run-1", 1, "workspace"));
  expect(screen.getByText("URL: https://example.org/responses")).toBeVisible();
  expect(screen.getByText(/^Time:/)).toBeVisible();
  expect(screen.queryByText(/^(Step: #|Prompt:|Completion:|Total:)/)).toBeNull();
});
it("handles an empty trace without exposing unavailable session links", async () => {
  vi.mocked(fetchRunDetail).mockResolvedValue({
    run: makeRun(),
    events: [],
    child_runs: [],
    can_open_session: false,
  });
  mount("?scope=global");
  expect(await screen.findByText("No recorded steps for this run.")).toBeVisible();
  expect(screen.queryByRole("link", { name: "Open session" })).toBeNull();
});

it("opens the session without a turn anchor for non-conversation runs", async () => {
  vi.mocked(fetchRunDetail).mockResolvedValue({
    run: makeRun({ agent_type: "compaction" }),
    events: [],
    child_runs: [],
    can_open_session: true,
  });
  mount();
  expect(await screen.findByRole("link", { name: "Open session" })).toHaveAttribute(
    "href",
    "/sessions/session-1",
  );
});

it("distinguishes a blocked Todo step from failure of the tool call", async () => {
  vi.mocked(fetchRunDetail).mockResolvedValue({
    session_title: "Live plan", can_open_session: true, run: makeRun(), child_runs: [],
    events: [makeEvent({ event_type: "tool_call", step_index: 1, tool_name: "todo",
      tool_action: "block", tool_target: "3", tool_intent: "Mark todo step 3 as blocked", success: true })],
  });
  mount();
  const row = await screen.findByRole("button", { name: /Mark todo step 3 as blocked/, pressed: false });
  expect(row.querySelector(".lucide-octagon-alert")).not.toBeNull();
  expect(row).not.toHaveTextContent("Failure");
});
