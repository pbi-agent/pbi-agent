import { act, fireEvent, render as rtlRender, screen, within } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { getBackgroundTaskOutput } from "../../api";

vi.mock("../../api", () => ({ getBackgroundTaskOutput: vi.fn() }));
import {
  BackgroundTasksPanel,
  FINISHED_PAGE_SIZE,
  formatElapsed,
  groupTasks,
} from "./BackgroundTasksPanel";
import type { BackgroundTask } from "../../types";

const routes = (ui: ReactElement) => (
  <MemoryRouter initialEntries={["/sessions/s"]}>
    <Routes>
      <Route path="/sessions/:sessionId" element={ui} />
      <Route path="/sessions/:sessionId/sub-agents/:subAgentId" element={<p>sub-agent page</p>} />
    </Routes>
  </MemoryRouter>
);

const render = (ui: ReactElement) => rtlRender(routes(ui));

const NOW = 1_800_000_000;

const task = (overrides: Partial<BackgroundTask> = {}): BackgroundTask => ({
  task_id: "bg-1",
  command: "npm run build",
  working_directory: "/w",
  status: "running",
  mode: "background",
  started_at: NOW,
  last_activity_at: NOW,
  elapsed_seconds: 3,
  ...overrides,
});

const finishedTask = (id: string, overrides: Partial<BackgroundTask> = {}) =>
  task({
    task_id: id,
    command: `cmd ${id}`,
    status: "completed",
    exit_code: 0,
    ended_at: NOW + 1,
    ...overrides,
  });

const rowOf = (taskId: string) => {
  const row = document.querySelector<HTMLElement>(`[data-task-row="${taskId}"]`);
  if (!row) throw new Error(`row ${taskId} not rendered`);
  return row;
};

const renderedRowIds = (group: "running" | "finished") =>
  Array.from(
    document.querySelectorAll(`[data-task-group="${group}"] [data-task-row]`),
  ).map((row) => row.getAttribute("data-task-row"));

/** Finished tasks fold away only while others are running. */
const openFinished = () => {
  const toggle = screen.getByRole("button", { name: /^Finished \(/ });
  if (toggle.getAttribute("aria-expanded") === "false") fireEvent.click(toggle);
};

afterEach(() => {
  vi.mocked(getBackgroundTaskOutput).mockReset();
  vi.useRealTimers();
});

describe("groupTasks", () => {
  it("splits by status and orders by last activity, then start, then id", () => {
    const { running, finished } = groupTasks([
      task({ task_id: "r-old", last_activity_at: NOW + 1 }),
      task({ task_id: "r-new", last_activity_at: NOW + 5 }),
      finishedTask("f-a", { last_activity_at: NOW + 2, started_at: NOW }),
      finishedTask("f-b", { last_activity_at: NOW + 2, started_at: NOW + 1 }),
      finishedTask("f-c", { status: "failed", last_activity_at: NOW + 9 }),
      finishedTask("f-d", { status: "killed", last_activity_at: NOW + 2, started_at: NOW + 1 }),
    ]);
    expect(running.map((t) => t.task_id)).toEqual(["r-new", "r-old"]);
    expect(finished.map((t) => t.task_id)).toEqual(["f-c", "f-b", "f-d", "f-a"]);
  });

  it.each(["completed", "failed", "killed", "timed_out"] as const)(
    "puts %s tasks in the finished group",
    (status) => {
      const { running, finished } = groupTasks([finishedTask("f", { status })]);
      expect(running).toHaveLength(0);
      expect(finished.map((t) => t.status)).toEqual([status]);
    },
  );
});

describe("BackgroundTasksPanel", () => {
  it("shows an empty state without tasks", () => {
    render(<BackgroundTasksPanel sessionId="s" tasks={[]} />);
    expect(screen.getByText("No tasks yet")).toBeInTheDocument();
    expect(
      screen.getByText("Shell commands the agent runs and background sub-agents appear here."),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Running/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Finished/ })).not.toBeInTheDocument();
  });

  it("opens Running and collapses Finished with counts, and toggles both", () => {
    render(
      <BackgroundTasksPanel
        sessionId="s"
        tasks={[
          task({ task_id: "r-1" }),
          finishedTask("f-1"),
          finishedTask("f-2", { status: "failed", exit_code: 1 }),
          finishedTask("f-3", { status: "killed" }),
          finishedTask("f-4", { status: "timed_out", exit_code: null }),
        ]}
      />,
    );
    const runningToggle = screen.getByRole("button", { name: "Running (1)" });
    const finishedToggle = screen.getByRole("button", { name: "Finished (4)" });
    expect(runningToggle).toHaveAttribute("aria-expanded", "true");
    expect(finishedToggle).toHaveAttribute("aria-expanded", "false");
    expect(renderedRowIds("running")).toEqual(["r-1"]);
    expect(renderedRowIds("finished")).toEqual([]);

    fireEvent.click(finishedToggle);
    expect(finishedToggle).toHaveAttribute("aria-expanded", "true");
    expect(renderedRowIds("finished")).toHaveLength(4);

    fireEvent.click(runningToggle);
    expect(runningToggle).toHaveAttribute("aria-expanded", "false");
    expect(renderedRowIds("running")).toEqual([]);
  });

  it("marks background rows and leaves foreground rows unmarked", () => {
    render(
      <BackgroundTasksPanel
        sessionId="s"
        tasks={[
          task({ task_id: "bg-1", intent: "Watch tests", mode: "background" }),
          task({ task_id: "fg-1", intent: "List files", mode: "foreground" }),
        ]}
      />,
    );
    expect(within(rowOf("bg-1")).getByText("Background")).toBeInTheDocument();
    expect(within(rowOf("fg-1")).queryByText("Background")).not.toBeInTheDocument();
    expect(rowOf("bg-1")).toHaveAttribute("data-task-mode", "background");
    expect(rowOf("fg-1")).toHaveAttribute("data-task-mode", "foreground");
  });

  it("shows outcome badges with exit codes and no badge for a success", () => {
    render(
      <BackgroundTasksPanel
        sessionId="s"
        tasks={[
          finishedTask("ok", { mode: "foreground" }),
          finishedTask("bad", { mode: "foreground", status: "failed", exit_code: 2 }),
          finishedTask("stopped", { mode: "foreground", status: "killed", exit_code: -9 }),
          finishedTask("slow", { mode: "foreground", status: "timed_out", exit_code: null }),
        ]}
      />,
    );
    openFinished();
    expect(within(rowOf("ok")).queryByText(/Failed|Killed|Timed out|Completed/)).toBeNull();
    expect(within(rowOf("bad")).getByText("Failed (exit 2)")).toBeInTheDocument();
    expect(within(rowOf("stopped")).getByText("Killed")).toBeInTheDocument();
    expect(within(rowOf("slow")).getByText("Timed out")).toBeInTheDocument();
  });

  it("moves a running task to the top when its activity is newer", () => {
    const first = task({ task_id: "a", command: "a", last_activity_at: NOW + 1 });
    const second = task({ task_id: "b", command: "b", last_activity_at: NOW + 2 });
    const { rerender } = render(<BackgroundTasksPanel sessionId="s" tasks={[first, second]} />);
    expect(renderedRowIds("running")).toEqual(["b", "a"]);

    rerender(
      routes(
        <BackgroundTasksPanel
          sessionId="s"
          tasks={[{ ...first, last_activity_at: NOW + 10 }, second]}
        />,
      ),
    );
    expect(renderedRowIds("running")).toEqual(["a", "b"]);
  });

  it("animates activity and status changes, but leaves unchanged polls alone", () => {
    const animate = vi.fn();
    const original = Object.getOwnPropertyDescriptor(Element.prototype, "animate");
    Object.defineProperty(Element.prototype, "animate", { configurable: true, value: animate });
    const offset = vi.spyOn(HTMLElement.prototype, "offsetTop", "get").mockImplementation(function (this: HTMLElement) {
      return [...document.querySelectorAll("[data-task-row]")].indexOf(this) * 32;
    });
    try {
      const a = task({ task_id: "a" });
      const b = task({ task_id: "b" });
      const panel = (current: BackgroundTask) => <BackgroundTasksPanel sessionId="s" tasks={[a, current]} />;
      const { rerender } = render(panel(b));
      const row = rowOf("b");
      rerender(routes(panel({ ...b, elapsed_seconds: 4 })));
      expect(animate).not.toHaveBeenCalled();
      rerender(routes(panel({ ...b, last_activity_at: NOW + 2 })));
      expect(rowOf("b")).toBe(row);
      expect(animate).toHaveBeenCalledWith([{ translate: "0 32px" }, { translate: "0 0" }], expect.anything());
      animate.mockClear();
      rerender(routes(<BackgroundTasksPanel sessionId="s" tasks={[finishedTask("b")]} />));
      expect(renderedRowIds("finished")).toEqual(["b"]);
      expect(animate.mock.contexts).toContain(rowOf("b"));
    } finally {
      offset.mockRestore();
      if (original) Object.defineProperty(Element.prototype, "animate", original);
      else Reflect.deleteProperty(Element.prototype, "animate");
    }
  });

  it("orders finished tasks with the most recently ended first", () => {
    render(
      <BackgroundTasksPanel
        sessionId="s"
        tasks={[
          finishedTask("early", { ended_at: NOW + 1, last_activity_at: NOW + 1 }),
          finishedTask("late", { ended_at: NOW + 8, last_activity_at: NOW + 8 }),
        ]}
      />,
    );
    openFinished();
    expect(renderedRowIds("finished")).toEqual(["late", "early"]);
  });

  it("pages finished tasks behind Show more", () => {
    const total = FINISHED_PAGE_SIZE + 2;
    render(
      <BackgroundTasksPanel
        sessionId="s"
        tasks={Array.from({ length: total }, (_, index) =>
          finishedTask(`f-${index}`, { last_activity_at: NOW + index }),
        )}
      />,
    );
    openFinished();
    expect(screen.getByRole("button", { name: `Finished (${total})` })).toBeInTheDocument();
    expect(renderedRowIds("finished")).toHaveLength(FINISHED_PAGE_SIZE);
    fireEvent.click(screen.getByRole("button", { name: "Show more" }));
    expect(renderedRowIds("finished")).toHaveLength(total);
    expect(screen.queryByRole("button", { name: "Show more" })).not.toBeInTheDocument();
  });

  it("shows finished tasks right away when nothing is running, and counts both", () => {
    render(<BackgroundTasksPanel sessionId="s" tasks={[finishedTask("f-1"), finishedTask("f-2")]} />);
    expect(screen.getByRole("button", { name: "Finished (2)" })).toHaveAttribute("aria-expanded", "true");
    const status = screen.getByRole("group", { name: "Tasks" });
    expect(status).toHaveTextContent("Nothing running");
    expect(status).toHaveTextContent("2 finished");
    expect(screen.queryByRole("button", { name: /clear|trash|delete/i })).not.toBeInTheDocument();
  });

  it("renders compact rows: title, duration and a destructive Stop button on running tasks", () => {
    const onKill = vi.fn();
    render(
      <BackgroundTasksPanel
        sessionId="s"
        tasks={[
          task({ task_id: "with-intent", intent: "Build the app", elapsed_seconds: 93, started_at: 0 }),
          task({ task_id: "no-intent", command: "ls -la", mode: "foreground", started_at: 0, elapsed_seconds: 5 }),
        ]}
        onKill={onKill}
      />,
    );
    const intentRow = rowOf("with-intent");
    expect(within(intentRow).getByText("Build the app")).toHaveAttribute("title", "npm run build");
    expect(within(rowOf("no-intent")).getByText("ls -la", { selector: "code" })).toBeInTheDocument();
    expect(intentRow.querySelector("[data-task-duration]")).not.toBeNull();

    const stop = within(intentRow).getByRole("button", { name: "Stop Build the app" });
    expect(stop).toHaveTextContent("Stop");
    expect(stop).toHaveAttribute("data-variant", "destructive");
    expect(stop).toHaveAttribute("data-size", "xs");
    fireEvent.click(stop);
    expect(onKill).toHaveBeenCalledWith("with-intent");
    fireEvent.click(within(rowOf("no-intent")).getByRole("button", { name: "Stop ls -la" }));
    expect(onKill).toHaveBeenCalledWith("no-intent");
  });

  it("shows no stop control on finished rows", () => {
    render(<BackgroundTasksPanel sessionId="s" tasks={[finishedTask("f-1")]} onKill={vi.fn()} />);
    openFinished();
    expect(within(rowOf("f-1")).queryByRole("button", { name: /^Stop/ })).toBeNull();
  });

  it("expands a shell row to show its command and output", async () => {
    vi.mocked(getBackgroundTaskOutput).mockResolvedValue({
      ...task({ task_id: "fg-1", mode: "foreground", command: "echo hi" }),
      stdout: "hi\n",
      stderr: "",
    });
    render(
      <BackgroundTasksPanel
        sessionId="s"
        tasks={[task({ task_id: "fg-1", mode: "foreground", command: "echo hi" })]}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Toggle output for echo hi" }));
    expect(await screen.findByText(/^hi/)).toBeInTheDocument();
    expect(screen.getByText("echo hi", { selector: "pre" })).toBeInTheDocument();
    expect(getBackgroundTaskOutput).toHaveBeenCalledWith("s", "fg-1");
  });

  it.each(["completed", "failed", "killed", "timed_out"] as const)(
    "keeps the same focused card and output through %s until closed",
    async (status) => {
      const live = task({ task_id: "live" });
      const other = task({ task_id: "other", command: "watch", last_activity_at: NOW + 1 });
      const done = { ...live, status, last_activity_at: NOW + 2 };
      const panel = (current: BackgroundTask) => (
        <BackgroundTasksPanel sessionId="s" tasks={[current, other, finishedTask("old")]} />
      );
      vi.mocked(getBackgroundTaskOutput)
        .mockResolvedValueOnce({ ...live, stdout: "progress", stderr: "" })
        .mockResolvedValueOnce({ ...done, stdout: "final output", stderr: "" });
      const { rerender } = render(panel(live));
      const card = rowOf("live");
      const toggle = within(card).getByRole("button", { name: /^Toggle output/ });
      toggle.focus();
      fireEvent.click(toggle);
      const output = await within(card).findByText("progress");
      output.scrollTop = 42;
      rerender(routes(panel(done)));
      expect(await within(card).findByText("final output")).toBe(output);
      expect(output.scrollTop).toBe(42);
      expect(toggle).toHaveFocus();
      expect(toggle).toHaveAttribute("aria-expanded", "true");
      expect(within(card).queryByRole("button", { name: /^Stop/ })).toBeNull();
      expect(rowOf("other").compareDocumentPosition(card)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
      fireEvent.click(toggle);
      expect(card).not.toBeInTheDocument();
      openFinished();
      expect(renderedRowIds("finished")).toEqual(["live", "old"]);
    },
  );

  it("retains output on transient polling errors and stops polling after completion", async () => {
    vi.useFakeTimers();
    const live = task();
    const other = task({ task_id: "other", command: "watch" });
    const done = finishedTask(live.task_id);
    const request = vi.mocked(getBackgroundTaskOutput).mockClear()
      .mockResolvedValueOnce({ ...live, stdout: "progress", stderr: "" })
      .mockRejectedValueOnce(new Error("Offline"))
      .mockResolvedValueOnce({ ...done, stdout: "final", stderr: "" });
    const { rerender } = render(<BackgroundTasksPanel sessionId="s" tasks={[live, other]} />);
    fireEvent.click(within(rowOf(live.task_id)).getByRole("button", { name: /^Toggle/ }));
    await act(() => vi.advanceTimersByTimeAsync(0));
    const output = screen.getByText("progress");
    await act(() => vi.advanceTimersByTimeAsync(1000));
    expect(screen.getByRole("alert")).toHaveTextContent("Offline");
    expect(output).toHaveTextContent("progress");
    rerender(routes(<BackgroundTasksPanel sessionId="s" tasks={[done, other]} />));
    await act(() => vi.advanceTimersByTimeAsync(3000));
    expect(request).toHaveBeenCalledTimes(3);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(output).toHaveTextContent("final");
  });

  it("retries a failed final refresh in place and stops after success", async () => {
    vi.useFakeTimers();
    const live = task();
    const done = finishedTask(live.task_id);
    const request = vi.mocked(getBackgroundTaskOutput).mockClear()
      .mockResolvedValueOnce({ ...live, stdout: "progress", stderr: "" })
      .mockRejectedValueOnce(new Error("Offline"))
      .mockResolvedValueOnce({ ...done, stdout: "final", stderr: "" });
    const { rerender } = render(<BackgroundTasksPanel sessionId="s" tasks={[live]} />);
    fireEvent.click(screen.getByRole("button", { name: /^Toggle output/ }));
    await act(() => vi.advanceTimersByTimeAsync(0));
    const output = screen.getByText("progress");
    rerender(routes(<BackgroundTasksPanel sessionId="s" tasks={[done]} />));
    await act(() => vi.advanceTimersByTimeAsync(999));
    expect(screen.getByRole("alert")).toHaveTextContent("Offline");
    expect(output).toHaveTextContent("progress");
    await act(() => vi.advanceTimersByTimeAsync(1));
    expect(output).toHaveTextContent("final");
    expect(screen.queryByRole("alert")).toBeNull();
    await act(() => vi.advanceTimersByTimeAsync(10000));
    expect(request).toHaveBeenCalledTimes(3);
  });

  it("offers manual retry after bounded final output retries", async () => {
    vi.useFakeTimers();
    const done = finishedTask("old");
    const request = vi.mocked(getBackgroundTaskOutput).mockClear();
    for (let i = 0; i < 4; i++) request.mockRejectedValueOnce(new Error("Offline"));
    request.mockResolvedValueOnce({ ...done, stdout: "recovered", stderr: "" });
    render(<BackgroundTasksPanel sessionId="s" tasks={[done]} />);
    openFinished();
    fireEvent.click(screen.getByRole("button", { name: /^Toggle output/ }));
    await act(() => vi.advanceTimersByTimeAsync(6999));
    expect(request).toHaveBeenCalledTimes(3);
    await act(() => vi.advanceTimersByTimeAsync(60000));
    expect(request).toHaveBeenCalledTimes(4);
    fireEvent.click(screen.getByRole("button", { name: "Retry output" }));
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(screen.getByText("recovered")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("ignores a late running response after the final output arrives", async () => {
    const live = task();
    const done = finishedTask(live.task_id);
    let resolveLate!: () => void;
    vi.mocked(getBackgroundTaskOutput)
      .mockImplementationOnce(() => new Promise((resolve) => {
        resolveLate = () => resolve({ ...live, stdout: "stale", stderr: "" });
      }))
      .mockResolvedValueOnce({ ...done, stdout: "done", stderr: "" });
    const { rerender } = render(<BackgroundTasksPanel sessionId="s" tasks={[live]} />);
    fireEvent.click(screen.getByRole("button", { name: /^Toggle output/ }));
    rerender(routes(<BackgroundTasksPanel sessionId="s" tasks={[done]} />));
    const output = await screen.findByText("done");
    await act(async () => {
      resolveLate();
      await Promise.resolve();
    });
    expect(output).toHaveTextContent("done");
    expect(screen.getByText("Completed")).toBeInTheDocument();
  });

  it("keeps expanded history visible when newer results push it past Show more", async () => {
    const old = finishedTask("old");
    const recent = Array.from({ length: FINISHED_PAGE_SIZE }, (_, index) =>
      finishedTask(String(index), { last_activity_at: NOW + index + 1 }),
    );
    vi.mocked(getBackgroundTaskOutput).mockResolvedValueOnce({ ...old, stdout: "old output", stderr: "" });
    const { rerender } = render(<BackgroundTasksPanel sessionId="s" tasks={[old]} />);
    openFinished();
    fireEvent.click(screen.getByRole("button", { name: /^Toggle output/ }));
    const output = await screen.findByText("old output");
    rerender(routes(<BackgroundTasksPanel sessionId="s" tasks={[...recent, old]} />));
    expect(output).toBeInTheDocument();
  });

  it("labels background sub-agents by intent and navigates to their session", () => {
    render(
      <BackgroundTasksPanel
        sessionId="s"
        tasks={[task({ kind: "sub_agent", intent: "Audit auth", command: "long task", sub_agent_id: "subagent-1" })]}
      />,
    );
    expect(within(rowOf("bg-1")).getByText("Background")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Open Audit auth agent session" }));
    expect(screen.getByText("sub-agent page")).toBeInTheDocument();
  });

  it("shows stored output for sub-agents that failed before getting an agent id", async () => {
    vi.mocked(getBackgroundTaskOutput).mockResolvedValue({
      task_id: "bg-1", status: "failed", stdout: "", stderr: "startup boom",
    } as never);
    render(
      <BackgroundTasksPanel
        sessionId="s"
        tasks={[task({ kind: "sub_agent", status: "failed", intent: "Audit auth", sub_agent_id: null })]}
      />,
    );
    openFinished();
    fireEvent.click(screen.getByRole("button", { name: "Toggle output for Audit auth" }));
    expect(await screen.findByText("startup boom")).toBeInTheDocument();
  });

  it("ticks the elapsed time of running tasks", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(NOW * 1000 + 5_000));
    render(<BackgroundTasksPanel sessionId="s" tasks={[task({ elapsed_seconds: 0 })]} />);
    const duration = () => rowOf("bg-1").querySelector("[data-task-duration]")?.textContent;
    expect(duration()).toBe("5s");
    act(() => {
      vi.advanceTimersByTime(3_000);
    });
    expect(duration()).toBe("8s");
  });

  it("formats elapsed time", () => {
    expect(formatElapsed(65)).toBe("1m 5s");
    expect(formatElapsed(4.7)).toBe("4s");
  });
});
