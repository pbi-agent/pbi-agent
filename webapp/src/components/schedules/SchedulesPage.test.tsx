import { inFrench } from "../../test/language";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../../api";
import { renderWithProviders } from "../../test/render";
import type { ConfigBootstrapPayload, ModelProfileView, Schedule, ScheduleRun } from "../../types";
import { AppSidebarLayout } from "../AppSidebar";
import { SchedulesPage } from "./SchedulesPage";
import { useSeenFailures } from "./useSchedules";

vi.mock("../../api", async (importOriginal) => ({
  ...(await importOriginal<typeof api>()),
  fetchSchedules: vi.fn(),
  fetchScheduleRuns: vi.fn(),
  fetchConfigBootstrap: vi.fn(),
  previewSchedule: vi.fn(),
  createSchedule: vi.fn(),
  updateSchedule: vi.fn(),
  deleteSchedule: vi.fn(),
  runSchedule: vi.fn(),
  stopSchedule: vi.fn(),
}));

const mocked = vi.mocked(api);

function run(values: Partial<ScheduleRun> = {}): ScheduleRun {
  return {
    run_id: "run-1",
    schedule_id: "check",
    reason: "schedule",
    status: "completed",
    due_at: "2026-01-02T08:00:00+00:00",
    created_at: "2026-01-02T08:00:00+00:00",
    started_at: "2026-01-02T08:00:00+00:00",
    finished_at: "2026-01-02T08:02:10+00:00",
    session_id: "session-1",
    profile_id: "fast",
    model: "small",
    summary: "All good.",
    error: null,
    ...values,
  };
}

function schedule(values: Partial<Schedule> = {}): Schedule {
  return {
    schedule_id: "check",
    workspace_key: "/project",
    workspace_path: "/Project",
    name: "Morning check",
    prompt: "Check the deps",
    profile_id: "fast",
    cron: "0 9 * * 1-5",
    enabled: true,
    allow_browser_use: false,
    catch_up: true,
    max_minutes: 60,
    next_run_at: "2026-01-05T08:00:00+00:00",
    created_at: "2026-01-01T08:00:00+00:00",
    updated_at: "2026-01-01T08:00:00+00:00",
    problem: null,
    active_run: null,
    last_run: run(),
    ...values,
  };
}

function profile(id: string, allowedTools: string[] | null, active = false): ModelProfileView {
  return {
    id,
    name: `${id} profile`,
    is_active_default: active,
    resolved_runtime: { allowed_tools: allowedTools },
  } as ModelProfileView;
}

const show = (...schedules: Schedule[]) => mocked.fetchSchedules.mockResolvedValue({ schedules, current_workspace: "/project", workspaces: { "/other": "/Other", "/project": "/Project" }, time_zone: "CET (UTC+01:00)" });

function CurrentPath() {
  return <div data-testid="path">{useLocation().pathname}</div>;
}

function renderPage(route = "/schedules") {
  const page = <SchedulesPage />;
  return renderWithProviders(
    <>
      <CurrentPath />
      <Routes>
        <Route path="/schedules" element={page} />
        <Route path="/schedules/:scheduleId" element={page} />
        <Route path="*" element={null} />
      </Routes>
    </>,
    { route },
  );
}

const path = () => screen.getByTestId("path").textContent;

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  useSeenFailures.setState({ runs: {} });
  show(schedule());
  mocked.fetchScheduleRuns.mockResolvedValue([run()]);
  mocked.fetchConfigBootstrap.mockResolvedValue({
    model_profiles: [profile("main", null, true), profile("fast", ["read_media"])],
  } as ConfigBootstrapPayload);
  mocked.previewSchedule.mockResolvedValue({ next_runs: ["2026-01-05T08:00:00+00:00"], error: null, time_zone: "CET (UTC+01:00)" });
});

it("translates an open schedule without changing its prompt or route", async () => {
  renderPage("/schedules/check");
  const details = await screen.findByRole("article", { name: "Morning check" });
  const action = await within(details).findByRole("button", { name: "Run now" });
  await inFrench(() => {
    expect(action).toHaveAccessibleName("Exécuter maintenant");
    expect(within(details).getByText("Check the deps")).toBeInTheDocument();
    expect(path()).toBe("/schedules/check");
  });
  expect(action).toHaveAccessibleName("Run now");
});

it("shows only the workspace folder in a task row", async () => {
  show(schedule({ workspace_path: "/home/me/Project/" }));
  renderPage();
  expect(await screen.findByTitle("/home/me/Project/")).toHaveTextContent(/^Project$/);
});

describe("tasks and their history", () => {
  it("shows a task, its settings and what it did", async () => {
    renderPage();
    const details = await screen.findByRole("article", { name: "Morning check" });
    expect(within(details).getByText("Check the deps")).toBeInTheDocument();
    expect(await within(details).findByText("fast profile")).toBeInTheDocument();
    expect(within(details).getByText(/^Stops after 60 min\. Missed times run once later\.$/)).toBeInTheDocument();
    const history = await within(details).findByRole("list", { name: "Runs" });
    expect(within(history).getByText("All good.")).toBeInTheDocument();
    expect(within(history).getByText("Done · 2 min 10 s")).toBeInTheDocument();
  });

  it("leads from a run to its session", async () => {
    renderPage();
    await userEvent.click(await screen.findByRole("link", { name: /^Open session from/ }));
    expect(path()).toBe("/sessions/session-1");
  });

  it("explains runs without a session and offers no link", async () => {
    mocked.fetchScheduleRuns.mockResolvedValue([
      run({ status: "skipped", session_id: null, started_at: null, summary: "", error: "The run before it was still working." }),
      run({ run_id: "run-2", status: "failed", reason: "catch_up", summary: "", error: "No credit left." }),
      run({ run_id: "run-3", status: "completed", reason: "manual", session_id: null }),
    ]);
    renderPage();
    const [skipped, failed, manual] = within(await screen.findByRole("list", { name: "Runs" })).getAllByRole("listitem");
    expect(skipped).toHaveTextContent("SkippedThe run before it was still working.");
    expect(within(skipped).queryByRole("link")).not.toBeInTheDocument();
    expect(failed).toHaveTextContent("caught up later");
    expect(failed).toHaveTextContent("No credit left.");
    expect(within(failed).getByRole("link")).toBeInTheDocument();
    expect(manual).toHaveTextContent("started by hand");
  });

  it("filters the history and loads older runs", async () => {
    const page = Array.from({ length: 25 }, (_, index) => run({ run_id: `run-${index}` }));
    mocked.fetchScheduleRuns.mockImplementation((_id, options) => Promise.resolve(
      // The last run of the first page moved to the second one in the meantime.
      options?.status ? [] : options?.offset ? [run({ run_id: "run-24" }), run({ run_id: "oldest" })] : page,
    ));
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Show older runs" }));
    await waitFor(() => expect(within(screen.getByRole("list", { name: "Runs" })).getAllByRole("listitem")).toHaveLength(26));
    expect(screen.queryByRole("button", { name: "Show older runs" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("radio", { name: "Failed" }));
    expect(await screen.findByText("No failed runs.")).toBeInTheDocument();
    expect(mocked.fetchScheduleRuns).toHaveBeenLastCalledWith("check", { status: "failed", limit: 25, offset: 0 });
  });

  it("opens the task that the address names", async () => {
    show(schedule(), schedule({ schedule_id: "other", name: "Other task" }));
    renderPage("/schedules/other");
    expect(await screen.findByRole("article", { name: "Other task" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("link", { name: /^Morning check/ }));
    expect(path()).toBe("/schedules/check");
    expect(await screen.findByRole("article", { name: "Morning check" })).toBeInTheDocument();
  });

  it("says when a task is gone", async () => {
    renderPage("/schedules/deleted");
    expect(await screen.findByText("This task does not exist any more")).toBeInTheDocument();
  });

  it("warns about a deleted model profile", async () => {
    show(schedule({ profile_id: "old", problem: "Model profile 'old' does not exist any more." }));
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent("Edit the task and choose another one.");
  });
});

describe("actions", () => {
  it("runs a task now, and stops one at work", async () => {
    mocked.runSchedule.mockImplementation(() => {
      const working = schedule({ active_run: run({ run_id: "run-2", status: "running", finished_at: null }) });
      show(working);
      return Promise.resolve(working);
    });
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Run now" }));
    expect(mocked.runSchedule.mock.calls[0][0]).toBe("check");
    await userEvent.click(await screen.findByRole("button", { name: "Stop" }));
    expect(mocked.stopSchedule.mock.calls[0][0]).toBe("check");
    expect(screen.getByRole("link", { name: /^Morning check.*Working/ })).toBeInTheDocument();
  });

  it("switches a task off in the list", async () => {
    renderPage();
    await userEvent.click(await screen.findByRole("switch", { name: "Run Morning check on schedule" }));
    expect(mocked.updateSchedule).toHaveBeenCalledWith("check", { enabled: false });
    expect(path()).toBe("/schedules");
  });

  it("asks before it deletes, and shows why it could not", async () => {
    mocked.deleteSchedule.mockRejectedValueOnce(new Error("This task is still working. Stop it first."));
    renderPage("/schedules/check");
    await userEvent.click(await screen.findByRole("button", { name: "Delete task" }));
    expect(mocked.deleteSchedule).not.toHaveBeenCalled();
    await userEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Delete" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("still working");
    mocked.deleteSchedule.mockImplementationOnce(() => {
      show();
      return Promise.resolve();
    });
    await userEvent.click(screen.getByRole("button", { name: "Delete task" }));
    await userEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Delete" }));
    expect(await screen.findByText("No scheduled tasks yet")).toBeInTheDocument();
    expect(path()).toBe("/schedules");
  });
});

describe("form", () => {
  it("creates a task with the usual time in two fields", async () => {
    show();
    mocked.createSchedule.mockImplementation(() => {
      show(schedule({ schedule_id: "new" }));
      return Promise.resolve(schedule({ schedule_id: "new" }));
    });
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "New task" }));
    const save = screen.getByRole("button", { name: "Create task" });
    expect(save).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Name"), "Morning check");
    await userEvent.type(screen.getByLabelText("Prompt"), "Check the deps");
    expect(await screen.findByText(/Times are in CET \(UTC\+01:00\)/)).toBeInTheDocument();
    expect(await screen.findByText("Can use all tools, including the shell.")).toBeInTheDocument();
    const browser = screen.getByRole("switch", { name: /control Chrome/ });
    expect(browser).not.toBeChecked();
    await userEvent.click(browser);
    await userEvent.click(save);
    expect(mocked.createSchedule).toHaveBeenCalledWith({
      workspace_key: "/project",
      name: "Morning check",
      prompt: "Check the deps",
      cron: "0 9 * * 1-5",
      profile_id: null,
      allow_browser_use: true,
      catch_up: true,
      max_minutes: 60,
    });
    await waitFor(() => expect(path()).toBe("/schedules/new"));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("selects a different workspace without switching the app", async () => {
    mocked.createSchedule.mockResolvedValue(schedule({ workspace_key: "/other", workspace_path: "/Other" }));
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "New task" }));
    const selector = screen.getByRole("combobox", { name: "Workspace" });
    expect(selector).toHaveTextContent("/Project (current)");
    await userEvent.click(selector);
    await userEvent.click(await screen.findByRole("option", { name: "/Other" }));
    await userEvent.type(screen.getByLabelText("Name"), "Other task");
    await userEvent.type(screen.getByRole("textbox", { name: "Prompt" }), "Check");
    await userEvent.click(screen.getByRole("button", { name: "Create task" }));
    await waitFor(() => expect(mocked.createSchedule).toHaveBeenCalledWith(expect.objectContaining({ workspace_key: "/other" })));
  });

  it("changes a task with a cron expression and explains mistakes", async () => {
    show(schedule({ cron: "0 9 1 * *" }));
    mocked.previewSchedule.mockImplementation((cron) => Promise.resolve(
      cron === "* * * * *"
        ? { next_runs: [], error: "Some runs would be only 1 min apart.", time_zone: "CET" }
        : { next_runs: ["2026-02-01T08:00:00+00:00"], error: null, time_zone: "CET" },
    ));
    mocked.updateSchedule.mockRejectedValueOnce(new Error("Some runs would be only 1 min apart."));
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Edit" }));
    const cron = screen.getByLabelText("Cron expression");
    expect(cron).toHaveValue("0 9 1 * *");
    expect(await screen.findByText("Can use: read_media.")).toBeInTheDocument();
    await userEvent.clear(cron);
    expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled();
    await userEvent.type(cron, "* * * * *");
    expect(await screen.findByRole("alert")).toHaveTextContent("only 1 min apart");
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(mocked.updateSchedule).toHaveBeenCalled());
    // The dialog stays open with the reason.
    expect(screen.getByRole("dialog", { name: "Edit scheduled task" })).toBeInTheDocument();
  });

  it("tells that a command can bring its own model", async () => {
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "New task" }));
    await userEvent.type(screen.getByRole("textbox", { name: "Prompt" }), "/review");
    expect(screen.getByText(/names a model profile of its own/)).toBeInTheDocument();
  });
});

describe("sidebar", () => {
  const sidebar = (page = <div />) => <AppSidebarLayout contextPanel={<div />}>{page}</AppSidebarLayout>;

  it("marks failures until somebody looks at them", async () => {
    show(schedule({ last_run: run({ status: "failed" }) }), schedule({ schedule_id: "fine" }));
    const first = renderWithProviders(sidebar(), { route: "/board" });
    expect(await screen.findByRole("link", { name: /^Scheduled\s*Failed scheduled tasks:\s*1$/ })).toHaveAttribute("href", "/schedules");
    first.unmount();

    const second = renderWithProviders(sidebar(<SchedulesPage />), { route: "/schedules" });
    await screen.findByRole("article");
    expect(screen.getByRole("link", { name: "Scheduled" })).toBeInTheDocument();
    second.unmount();

    // Another failure of the same task counts again.
    show(schedule({ last_run: run({ status: "failed", run_id: "run-9" }) }));
    renderWithProviders(sidebar(), { route: "/board" });
    expect(await screen.findByRole("link", { name: /Failed scheduled tasks:\s*1/ })).toBeInTheDocument();
  });

  it("stays selected on the page of a task", () => {
    renderWithProviders(sidebar(), { route: "/schedules/check" });
    expect(screen.getByRole("link", { name: "Scheduled" })).toHaveAttribute("data-active", "true");
  });
});
