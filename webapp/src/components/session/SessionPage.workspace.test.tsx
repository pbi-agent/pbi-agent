import {
  setupSessionPage,
  composerFocusMock,
  findWorkspacePanel,
  sessionTimelineMock,
  getReadout,
  getStatusLine,
  makeSessionRecord,
  renderSessionRoute,
  dispatchWindowKeydown,
} from "./SessionPage.setup";
import userEvent from "@testing-library/user-event";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { useTerminalStore } from "../terminal/terminalStore";
import {
  fetchSessionDetail,
  fetchSessions,
  fetchWorkspaceFileChanges,
  fetchWorkspaceFileDiff,
  fetchWorkspaceFilePreview,
  fetchWorkspaceFileTree,
  refreshWorkspaceFileTree,
} from "../../api";
import { useSidebarStore } from "../../hooks/useSidebar";
import { createEmptySessionState, getSavedSessionKey, useSessionStore } from "../../store";
import type { SessionDetailPayload } from "../../types";

describe("SessionPage", () => {
  // The page loads these on demand, which can take a moment in a busy test run.
  beforeAll(() => Promise.all([import("../workspace/FilesView"), import("../workspace/ChangesView")]));
  setupSessionPage();

  it("shows a Todo tab only when the workspace has a TODO.md and opens it", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchWorkspaceFileTree).mockResolvedValue({
      items: [
        { path: "README.md", kind: "file" },
        { path: "TODO.md", kind: "file", git_status: "?" },
      ],
      scan_status: "ready",
      is_stale: false,
      file_count: 2,
      index_generation: "test-generation",
      index_revision: 1,
      truncated: false,
      search_approximated: false,
      error: null,
    });
    vi.mocked(fetchWorkspaceFilePreview).mockResolvedValue({
      path: "TODO.md",
      content: "- [x] Done item\n- [ ] Next item\n",
      size_bytes: 32,
      truncated: false,
      error: null,
    });

    renderSessionRoute("/sessions/session-1");

    await user.click(await screen.findByRole("button", { name: "Open workspace panel" }));
    const toggle = await screen.findByRole("tab", { name: "Todo" });
    expect(toggle).toHaveAttribute("aria-keyshortcuts", "Alt+Shift+T");
    await waitFor(() => expect(getReadout(toggle)).toHaveTextContent("1/2"));
    await user.click(toggle);

    const panel = await findWorkspacePanel();
    expect(await within(panel).findByText("Next item")).toBeInTheDocument();
    expect(fetchWorkspaceFilePreview).toHaveBeenCalledWith("/workspace", "TODO.md");
    expect(within(panel).getByRole("tab", { name: "Todo" })).toHaveAttribute("aria-selected", "true");
    // Another view comes to the front, and the first one stays as it was.
    await user.click(within(panel).getByRole("tab", { name: "Terminal" }));
    expect(await within(panel).findByText("Terminal panel")).toBeVisible();
    expect(within(panel).getByText("Next item")).not.toBeVisible();

    await user.keyboard("{Alt>}{Shift>}T{/Shift}{/Alt}");
    expect(within(panel).getByText("Next item")).toBeVisible();

    await user.click(within(panel).getByRole("button", { name: "Close panel" }));
    await waitFor(() => expect(panel).not.toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Open workspace panel" })).toHaveAttribute("aria-keyshortcuts", "Alt+Shift+T");
  });

  it("updates the branch with workspace refreshes and hides it outside Git", async () => {
    useSidebarStore.setState({ isOpen: false });
    const tree = await fetchWorkspaceFileTree("/workspace");
    vi.mocked(fetchWorkspaceFileTree).mockResolvedValue({ ...tree, git_repository: true, git_branch: "feature/chat" });
    const { queryClient } = renderSessionRoute("/sessions/session-1");
    const statusLine = within(getStatusLine());
    expect(await statusLine.findByLabelText("Branch feature/chat")).toBeInTheDocument();
    vi.mocked(fetchWorkspaceFileTree).mockResolvedValue({ ...tree, git_repository: true, git_detached_head: "abc1234567" });
    await act(async () => { await queryClient.invalidateQueries({ queryKey: ["workspace-file-tree"] }); });
    expect(await statusLine.findByRole("button", { name: "No branch" })).toHaveAttribute("title", expect.stringContaining("at abc1234"));
    expect(screen.queryAllByText("feature/chat")).toHaveLength(0);
    vi.mocked(fetchWorkspaceFileTree).mockResolvedValue({ ...tree, git_repository: false });
    await act(async () => { await queryClient.invalidateQueries({ queryKey: ["workspace-file-tree"] }); });
    await waitFor(() => expect(screen.queryAllByText("No branch")).toHaveLength(0));
  });

  it("updates the Todo progress on tree refreshes in the workspace tab", async () => {
    const setTodo = (content: string) => {
      vi.mocked(fetchWorkspaceFilePreview).mockResolvedValue({
        path: "TODO.md", content, size_bytes: content.length, truncated: false, error: null,
      });
    };
    vi.mocked(fetchWorkspaceFileTree).mockResolvedValue({
      ...await fetchWorkspaceFileTree("/workspace"),
      items: [{ path: "TODO.md", kind: "file" }],
    });
    setTodo("- [x] One\n- [ ] Two\n- [ ] Three\n");
    const { queryClient } = renderSessionRoute("/sessions/session-1");
    fireEvent.click(await screen.findByRole("button", { name: "Open workspace panel" }));
    const toggle = await screen.findByRole("tab", { name: "Todo" });
    await waitFor(() => expect(getReadout(toggle)).toHaveTextContent("1/3"));

    // Dropped items are not work that is left, and an empty list has no progress.
    for (const [content, text] of [
      ["- [x] One\n- [x] Two\n- [-] Three\n", "2/2"],
      ["Notes only\n", null],
      ["- [ ] Again\n", "0/1"],
    ] as const) {
      setTodo(content);
      await act(async () => {
        await queryClient.invalidateQueries({ queryKey: ["workspace-file-tree"] });
      });
      await waitFor(() => expect(getReadout(toggle)?.textContent ?? null).toBe(text));
    }
  });

  it("shows the Todo strip in a session, and opens the list at the pressed step", async () => {
    const user = userEvent.setup();
    const scrollIntoView = vi.fn();
    Element.prototype.scrollIntoView = scrollIntoView;
    vi.mocked(fetchWorkspaceFileTree).mockResolvedValue({
      ...await fetchWorkspaceFileTree("/workspace"),
      items: [{ path: "TODO.md", kind: "file" }],
    });
    const content = "- [x] One\n- [>] Two\n- [ ] Three\n";
    vi.mocked(fetchWorkspaceFilePreview).mockResolvedValue({
      path: "TODO.md", content, size_bytes: content.length, truncated: false, error: null,
    });
    renderSessionRoute("/sessions/session-1");
    await user.click(await screen.findByRole("button", { name: "Pending: Three" }));
    const panel = await findWorkspacePanel();
    expect(within(panel).getByRole("tab", { name: "Todo" })).toHaveAttribute("aria-selected", "true");
    const item = (await within(panel).findByText("Three")).closest("li");
    await waitFor(() => expect(scrollIntoView.mock.contexts).toContain(item));
  });

  it("keeps the Todo strip out of a session that has not started", async () => {
    vi.mocked(fetchWorkspaceFileTree).mockResolvedValue({
      ...await fetchWorkspaceFileTree("/workspace"),
      items: [{ path: "TODO.md", kind: "file" }],
    });
    renderSessionRoute("/sessions");
    fireEvent.click(await screen.findByRole("button", { name: "Open workspace panel" }));
    expect(await screen.findByRole("tab", { name: "Todo" })).toBeInTheDocument();
    expect(document.querySelector("[data-todo-strip]")).toBeNull();
  });

  it("hides the Todo tab and strip when the workspace has no TODO.md", async () => {
    renderSessionRoute("/sessions/session-1");

    fireEvent.click(await screen.findByRole("button", { name: "Open workspace panel" }));
    await waitFor(() => {
      expect(fetchWorkspaceFileTree).toHaveBeenCalled();
    });
    expect(screen.queryByRole("tab", { name: "Todo" })).not.toBeInTheDocument();
    expect(document.querySelector("[data-todo-strip]")).toBeNull();
    expect(fetchWorkspaceFilePreview).not.toHaveBeenCalled();
  });

  it.each([true, false])("names the workspace in the status line when the sidebar is open: %s", async (isOpen) => {
    act(() => {
      useSidebarStore.setState({ isOpen });
    });
    const user = userEvent.setup();
    renderSessionRoute("/sessions/session-1");

    const workspace = await within(getStatusLine()).findByRole("button", { name: "Workspace: demo" });
    expect(workspace).toHaveTextContent("demo");
    await user.click(workspace);
    expect(await screen.findByRole("menuitem", { name: "Choose folder…" })).toBeInTheDocument();
  });

  it.each([true, false])("titles the page with the session when the sidebar is open: %s", async (isOpen) => {
    act(() => {
      useSidebarStore.setState({ isOpen });
    });
    renderSessionRoute("/sessions/session-1");
    expect(await screen.findByRole("heading", { level: 1, name: "Planning session" })).toBeInTheDocument();
  });

  it("continues the title with the agent being viewed", async () => {
    const key = getSavedSessionKey("session-1");
    useSessionStore.setState((state) => ({
      ...state,
      sessionIndex: { "session-1": key },
      sessionsByKey: {
        [key]: {
          ...createEmptySessionState(),
          key,
          sessionId: "session-1",
          connection: "connected",
          subAgents: { "sub-1": { title: "Researcher · Read the docs", status: "completed" } },
        },
      },
    }));
    renderSessionRoute("/sessions/session-1/sub-agents/sub-1");
    expect(await screen.findByRole("heading", { level: 1, name: "Planning session › Researcher" })).toBeInTheDocument();
  });

  it("shows no title until the session record has loaded, and none for a new session", async () => {
    vi.mocked(fetchSessions).mockResolvedValue([]);
    vi.mocked(fetchSessionDetail).mockReturnValue(new Promise<SessionDetailPayload>(() => {}));

    const { unmount } = renderSessionRoute("/sessions/session-1");
    await screen.findByRole("button", { name: "Open workspace panel" });
    expect(screen.queryByRole("heading", { level: 1 })).not.toBeInTheDocument();
    expect(screen.queryByText("Untitled session")).not.toBeInTheDocument();
    unmount();

    renderSessionRoute("/sessions");
    await screen.findByRole("button", { name: "Open workspace panel" });
    expect(screen.queryByRole("heading", { level: 1 })).not.toBeInTheDocument();
  });

  it("leads back to the scheduled task that started the session", async () => {
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ schedule_id: "check" }),
      history_items: [],
      active_live_session: null,
    } satisfies SessionDetailPayload);
    renderSessionRoute("/sessions/session-1");
    expect(await screen.findByRole("link", { name: "Open scheduled task" })).toHaveAttribute("href", "/schedules/check");
  });

  it("fades in a title that replaces the previous one for the same session", async () => {
    const { queryClient } = renderSessionRoute("/sessions/session-1");
    const placeholder = await screen.findByText("Planning session");
    expect(placeholder).toHaveAttribute("data-session-title");
    expect(placeholder).not.toHaveAttribute("data-text-transition");

    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ title: "Generated title" }),
      history_items: [],
      active_live_session: null,
    } satisfies SessionDetailPayload);
    vi.mocked(fetchSessions).mockResolvedValue([makeSessionRecord({ title: "Generated title" })]);
    await act(async () => {
      await queryClient.invalidateQueries();
    });

    const generated = await screen.findByText("Generated title");
    expect(generated).toHaveAttribute("data-text-transition");
  });

  it("opens the workspace panel with its files, and is closed by default", async () => {
    const user = userEvent.setup();
    renderSessionRoute("/sessions/session-1");

    const toggle = await screen.findByRole("button", { name: "Open workspace panel" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(toggle).toHaveAttribute("aria-keyshortcuts", "Alt+Shift+E");
    expect(screen.queryByRole("complementary", { name: "Workspace panel" })).not.toBeInTheDocument();

    await user.click(toggle);

    const panel = await findWorkspacePanel();
    // Ready to type a file name.
    await waitFor(() => expect(within(panel).getByRole("combobox", { name: "Search files" })).toHaveFocus());
    const srcFolder = await within(panel).findByRole("button", { name: "src" });
    const readmeFile = within(panel).getByRole("button", { name: "README.md" });
    expect(srcFolder.querySelector('img[data-icon-name="folder-src"]')).toBeInTheDocument();
    expect(readmeFile.querySelector('img[data-icon-name="readme"]')).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "File preview" })).not.toBeInTheDocument();
    // Also without git, because that is where a history starts.
    expect(within(panel).getByRole("tab", { name: "Changes" })).toBeInTheDocument();
  });

  it.each([
    ["Files", "/sessions"],
    ["Tasks", "/sessions/session-1"],
    ["Terminal", "/sessions"],
  ])("keeps the chat filling its panel when toggling %s", async (view, route) => {
    const user = userEvent.setup();
    renderSessionRoute(route);

    await screen.findByRole("button", { name: "Open workspace panel" });
    // Toggling must not remount the chat: the composer would lose its draft.
    const composerNode = screen.getByText("Composer input enabled true");

    for (let cycle = 0; cycle < 2; cycle += 1) {
      await user.click(await screen.findByRole("button", { name: "Open workspace panel" }));
      const tab = await screen.findByRole("tab", { name: view });
      if (cycle === 0) await user.click(tab);
      expect(tab).toHaveAttribute("aria-selected", "true");
      expect(screen.getByTestId("session-files")).toBeInTheDocument();
      expect(screen.getByText("Composer input enabled true")).toBe(composerNode);

      // Panel.className styles the library's inner content wrapper. It must
      // distribute height to the chat, rather than size it to its contents.
      const chatPanel = screen.getByTestId("session-main").firstElementChild;
      expect(chatPanel).toHaveClass("flex", "min-h-0", "flex-col");
      expect(chatPanel?.firstElementChild).toHaveClass("flex-1", "min-h-0", "flex-col");

      composerFocusMock.mockClear();
      await user.click(screen.getByRole("button", { name: "Close panel" }));
      await waitFor(() => expect(screen.queryByTestId("session-files")).not.toBeInTheDocument());
      expect(screen.getByText("Composer input enabled true")).toBe(composerNode);
      expect(composerFocusMock).toHaveBeenCalled();
    }
  });

  it("handles repeated external terminal requests after switching views", async () => {
    const user = userEvent.setup();
    renderSessionRoute("/sessions/session-1");
    await screen.findByRole("button", { name: "Open workspace panel" });
    for (let request = 0; request < 2; request++) {
      act(() => useTerminalStore.getState().setOpen(true));
      expect(await screen.findByText("Terminal panel")).toBeVisible();
      await user.click(screen.getByRole("tab", { name: "Tasks" }));
      // Out of sight, but still connected.
      expect(screen.getByText("Terminal panel")).not.toBeVisible();
      expect(useTerminalStore.getState().open).toBe(false);
    }
  });

  it("keeps the panel through its exit and cancels the cleanup when it opens again", async () => {
    const user = userEvent.setup();
    renderSessionRoute("/sessions/session-1");
    await user.keyboard("{Alt>}{Shift>}B{/Shift}{/Alt}");
    const column = screen.getByTestId("session-files");
    let finish!: () => void;
    const finished = new Promise<void>(resolve => { finish = resolve; });
    Object.defineProperty(column, "getAnimations", { value: () => [{ finished }] });

    await user.click(screen.getByRole("button", { name: "Close panel" }));
    expect(column).toBeInTheDocument();
    expect(column).toHaveAttribute("inert");
    expect(column.parentElement).toHaveAttribute("data-session-split", "closed");

    await user.click(screen.getByRole("button", { name: "Open workspace panel" }));
    await act(async () => {
      finish();
      await finished;
    });
    expect(column).toBeInTheDocument();
    expect(column).not.toHaveAttribute("inert");
    expect(column.parentElement).toHaveAttribute("data-session-split", "open");
  });

  it("covers the window in full mode, and Escape goes back one step at a time", async () => {
    const user = userEvent.setup();
    renderSessionRoute("/sessions/session-1");
    await user.keyboard("{Alt>}{Shift>}B{/Shift}{/Alt}");
    const composerNode = screen.getByText("Composer input enabled true");
    const panel = await findWorkspacePanel();
    const chat = screen.getByTestId("session-main");
    expect(panel).toHaveAttribute("data-workspace-panel", "beside");

    await user.click(within(panel).getByRole("button", { name: "Full mode" }));
    expect(panel).toHaveAttribute("data-workspace-panel", "full");
    expect(chat).toHaveAttribute("inert");
    expect(within(panel).getByRole("button", { name: "Leave full mode" })).toHaveAttribute("aria-pressed", "true");

    await user.keyboard("{Escape}");
    expect(panel).toHaveAttribute("data-workspace-panel", "beside");
    expect(chat).not.toHaveAttribute("inert");
    await user.keyboard("f");
    expect(panel).toHaveAttribute("data-workspace-panel", "full");
    // The button is gone afterwards, so the focus moves on.
    await user.click(within(panel).getByRole("button", { name: "Leave full mode" }));
    expect(panel).toHaveAttribute("data-workspace-panel", "beside");

    await user.keyboard("f");
    composerFocusMock.mockClear();
    await user.click(within(panel).getByRole("button", { name: "Back to chat" }));
    expect(panel).toHaveAttribute("data-workspace-panel", "beside");
    expect(composerFocusMock).toHaveBeenCalledOnce();

    act(() => panel.focus());
    await user.keyboard("{Escape}");
    await waitFor(() => expect(panel).not.toBeInTheDocument());
    expect(screen.getByText("Composer input enabled true")).toBe(composerNode);

    // The next opening starts next to the chat again.
    await user.click(screen.getByRole("button", { name: "Open workspace panel" }));
    expect(await findWorkspacePanel()).toHaveAttribute("data-workspace-panel", "beside");
  });

  it("opens in full mode with Alt+Shift+F, and leaves it with the same keys", async () => {
    renderSessionRoute("/sessions/session-1");
    await screen.findByRole("button", { name: "Open workspace panel" });
    const keys = { key: "f", code: "KeyF", altKey: true, shiftKey: true };
    dispatchWindowKeydown(keys);
    const panel = await findWorkspacePanel();
    expect(panel).toHaveAttribute("data-workspace-panel", "full");
    expect(within(panel).getByRole("tab", { name: "Files" })).toHaveAttribute("aria-selected", "true");
    dispatchWindowKeydown(keys);
    await waitFor(() => expect(panel).toHaveAttribute("data-workspace-panel", "beside"));
  });

  it("tells in full mode that the agent has a question", async () => {
    const user = userEvent.setup();
    renderSessionRoute("/sessions/session-1");
    await screen.findByRole("heading", { level: 1, name: "Planning session" });
    act(() => useSessionStore.setState(({ sessionsByKey }) => ({
      sessionsByKey: Object.fromEntries(Object.entries(sessionsByKey).map(([key, session]) => [
        key, { ...session, pendingUserQuestions: { prompt_id: "prompt-1", questions: [] } },
      ])),
    })));
    await user.keyboard("{Alt>}{Shift>}B{/Shift}{/Alt}");
    await user.click(await screen.findByRole("button", { name: "Full mode" }));
    expect(screen.getByRole("button", { name: "Back to chat: the agent has a question" })).toBeInTheDocument();
  });

  it.each([
    ["foreground", "running", "1"],
    ["background", "running", "1"],
    ["foreground", "completed", null],
    ["background", "completed", null],
  ] as const)(
    "counts running tasks: a %s task that is %s shows %s",
    async (mode, status, count) => {
      const key = getSavedSessionKey("session-1");
      useSessionStore.setState((state) => ({
        ...state,
        sessionIndex: { "session-1": key },
        sessionsByKey: {
          [key]: {
            ...createEmptySessionState(),
            key,
            sessionId: "session-1",
            connection: "connected",
            backgroundTasks: [
              {
                task_id: "bg-1",
                command: "sleep 5",
                working_directory: "/workspace",
                status,
                mode,
                started_at: 1,
                last_activity_at: 1,
                elapsed_seconds: 0,
              },
            ],
          },
        },
      }));
      renderSessionRoute("/sessions/session-1");

      fireEvent.click(await screen.findByRole("button", { name: "Open workspace panel" }));
      const toggle = await screen.findByRole("tab", { name: "Tasks" });
      expect(getReadout(toggle)?.textContent ?? null).toBe(count);
    },
  );

  it("polls the file tree slowly while no files are on screen", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      renderSessionRoute("/sessions/session-1");
      // Flush the initial query notifications and hydration before measuring polling.
      await act(async () => { await vi.advanceTimersByTimeAsync(1); });
      await screen.findByRole("button", { name: "Open workspace panel" });
      await waitFor(() => expect(fetchWorkspaceFileTree).toHaveBeenCalledTimes(1));

      await act(async () => {
        await vi.advanceTimersByTimeAsync(10_000);
      });
      expect(fetchWorkspaceFileTree).toHaveBeenCalledTimes(1);

      await act(async () => {
        await vi.advanceTimersByTimeAsync(6_000);
      });
      expect(fetchWorkspaceFileTree).toHaveBeenCalledTimes(2);
    } finally {
      vi.useRealTimers();
    }
  });

  it("polls the file tree once per interval while files are on screen", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
      renderSessionRoute("/sessions/session-1");
      // Flush the initial query notifications and hydration before measuring polling.
      await act(async () => { await vi.advanceTimersByTimeAsync(1); });
      await user.click(await screen.findByRole("button", { name: "Open workspace panel" }));
      await screen.findByRole("button", { name: "src" });
      const callsAfterOpen = vi.mocked(fetchWorkspaceFileTree).mock.calls.length;
      expect(callsAfterOpen).toBe(1);

      await act(async () => {
        await vi.advanceTimersByTimeAsync(10_000);
      });
      // SessionPage owns the fast poll while open: ~5 requests in 10s. Guards
      // against the open explorer silently losing its poller.
      const pollCount = vi.mocked(fetchWorkspaceFileTree).mock.calls.length - callsAfterOpen;
      expect(pollCount).toBeGreaterThanOrEqual(4);
      expect(pollCount).toBeLessThanOrEqual(6);
    } finally {
      vi.useRealTimers();
    }
  });

  it("counts changed files in the status line and opens them all", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchWorkspaceFileTree).mockResolvedValue({
      items: [
        { path: "src/app.ts", kind: "file", git_status: "M" },
        { path: "README.md", kind: "file" },
      ],
      scan_status: "ready",
      is_stale: false,
      file_count: 2,
      index_generation: "test-generation",
      index_revision: 1,
      truncated: false,
      search_approximated: false,
      error: null,
      git_repository: true,
    });
    vi.mocked(fetchWorkspaceFileChanges).mockResolvedValue([
      { path: "src/app.ts", status: "M", version: "1", additions: 1, deletions: 1 },
    ]);
    vi.mocked(fetchWorkspaceFileDiff).mockResolvedValue({
      path: "src/app.ts", complete: true, error: null,
      diff: "diff --git a/src/app.ts b/src/app.ts\n@@ -1,1 +1,1 @@\n-const old = 1;\n+const fresh = 1;\n",
    });
    renderSessionRoute("/sessions/session-1");

    const changes = await screen.findByRole("button", { name: "1 changed file" });
    expect(changes).toHaveTextContent("±1");
    await user.hover(changes);
    expect(await screen.findByRole("tooltip")).toHaveTextContent("Review 1 changed file");

    await user.click(changes);
    const section = await screen.findByRole("region", { name: "src/app.ts" });
    expect(await within(section).findByRole("group", { name: "Change at line 1: 1 added, 1 removed" })).toHaveTextContent("const fresh = 1;");
    expect(changes).toHaveAttribute("aria-pressed", "true");

    await user.click(changes);
    await waitFor(() => expect(section).not.toBeInTheDocument());
  });

  it("leaves the change count out without changed files", async () => {
    const user = userEvent.setup();
    renderSessionRoute("/sessions/session-1");

    const toggle = await screen.findByRole("button", { name: "Open workspace panel" });
    await waitFor(() => {
      expect(fetchWorkspaceFileTree).toHaveBeenCalled();
    });
    expect(screen.queryByRole("button", { name: /changed file/ })).not.toBeInTheDocument();

    await user.hover(toggle);
    const tasks = await screen.findByRole("button", { name: /^Tasks/ });
    expect(screen.queryByTestId("session-files")).not.toBeInTheDocument();
    expect(within(getStatusLine()).queryByRole("button", { name: /^Open (Files|Terminal|Tasks|Todo)/ })).not.toBeInTheDocument();
    await user.click(tasks);
    expect(await screen.findByRole("tab", { name: "Tasks" })).toHaveAttribute("aria-selected", "true");
  });

  it("ignores the hover caused by closing the panel until the pointer returns", async () => {
    renderSessionRoute("/sessions/session-1");
    fireEvent.click(await screen.findByRole("button", { name: "Open workspace panel" }));
    const panel = await findWorkspacePanel();
    fireEvent.click(within(panel).getByRole("button", { name: "Close panel" }));
    const toggle = screen.getByRole("button", { name: "Open workspace panel" });

    fireEvent.pointerOver(toggle, { pointerType: "mouse" });
    // Let the zero-delay hover card timer run.
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)); });
    expect(screen.queryByRole("button", { name: /^Tasks/ })).not.toBeInTheDocument();

    fireEvent.pointerOut(toggle, { pointerType: "mouse" });
    fireEvent.pointerOver(toggle, { pointerType: "mouse" });
    expect(await screen.findByRole("button", { name: /^Tasks/ })).toBeInTheDocument();
  });

  it("toggles the files with Alt+Shift+E", async () => {
    renderSessionRoute("/sessions/session-1");
    await screen.findByRole("button", { name: "Open workspace panel" });
    const keys = { key: "e", code: "KeyE", altKey: true, shiftKey: true };

    const first = dispatchWindowKeydown(keys);
    expect(first.event.defaultPrevented).toBe(true);
    expect(first.dispatchResult).toBe(false);
    const panel = await findWorkspacePanel();

    const second = dispatchWindowKeydown(keys);
    expect(second.event.defaultPrevented).toBe(true);
    expect(second.dispatchResult).toBe(false);
    await waitFor(() => expect(panel).not.toBeInTheDocument());
  });

  it("previews files from the auto-refreshing file tree", async () => {
    const user = userEvent.setup();
    renderSessionRoute("/sessions/session-1");

    await user.click(await screen.findByRole("button", { name: "Open workspace panel" }));

    expect(screen.queryByRole("button", { name: "Refresh file tree" })).not.toBeInTheDocument();
    const srcFolder = await screen.findByRole("button", { name: "src" });
    expect(screen.queryByRole("button", { name: "app.ts" })).not.toBeInTheDocument();
    expect(srcFolder.querySelector('img[data-icon-name="folder-src"]')).toBeInTheDocument();

    await user.click(srcFolder);
    expect(srcFolder.querySelector('img[data-icon-name="folder-src-open"]')).toBeInTheDocument();
    const appFile = await screen.findByRole("button", { name: "app.ts" });
    expect(appFile.querySelector('img[data-icon-name="typescript"]')).toBeInTheDocument();
    await user.click(appFile);

    await waitFor(() => {
      expect(fetchWorkspaceFilePreview).toHaveBeenCalledWith("/workspace", "src/app.ts");
    });
    expect(await screen.findByRole("button", { name: "Show src/app.ts in the file tree" })).toBeInTheDocument();
  });

  it("reveals workspace files from saved assistant links without navigating", async () => {
    const user = userEvent.setup();
    const { TimelineEntry } = await import("./TimelineEntry");
    sessionTimelineMock.mockImplementation(({ items }) =>
      items.map((item) => item.kind === "message" ? <TimelineEntry key={item.itemId} item={item} /> : null),
    );
    const path = "docs/04_commercial_assessment.md";
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord(),
      active_live_session: null,
      history_items: [{
        item_id: "msg-assessment",
        message_id: "msg-assessment",
        role: "assistant",
        content: `[Pilot criteria](${path}) · [Screenshot](images/my%20shot.PNG) · [Full link](${window.location.origin}/sessions/${path}) · https://markdown.new/`,
        markdown: true,
        part_ids: { content: "part-assessment", file_paths: [], image_attachments: [] },
        file_paths: [],
        image_attachments: [],
        historical: true,
        created_at: "2026-11-20T09:55:38Z",
      }],
    });
    vi.mocked(fetchWorkspaceFileTree).mockResolvedValue({
      items: [{ path, kind: "file" }],
      scan_status: "ready",
      is_stale: false,
      file_count: 1,
      index_generation: "test-generation",
      index_revision: 1,
      truncated: false,
      search_approximated: false,
      error: null,
    });
    vi.mocked(fetchWorkspaceFilePreview).mockResolvedValue({
      path,
      content: "# Pilot criteria overview",
      size_bytes: 25,
      truncated: false,
      error: null,
    });
    renderSessionRoute("/sessions/session-1");

    const link = await screen.findByRole("link", { name: "Pilot criteria" });
    const webLink = screen.getByRole("link", { name: "https://markdown.new/" });
    expect(webLink).toHaveAttribute("target", "_blank");
    expect(fireEvent.click(webLink)).toBe(true);
    expect(screen.queryByRole("complementary", { name: "Workspace panel" })).not.toBeInTheDocument();
    expect(fireEvent.click(link)).toBe(false);
    const panel = await findWorkspacePanel();
    const preview = await within(panel).findByRole("region", { name: "File preview" });
    expect(await within(preview).findByRole("heading", { name: "Pilot criteria overview" })).toBeInTheDocument();
    expect(fetchWorkspaceFilePreview).toHaveBeenCalledWith("/workspace", path);
    // The file gets all the room, and the keys of the page work right away.
    expect(panel.querySelector("[data-slot=panel-split]")).toHaveAttribute("data-nav", "closed");
    expect(panel.querySelector(`[data-document-path="${path}"]`)).toHaveFocus();

    await user.keyboard("e");
    expect(panel.querySelector("[data-slot=panel-split]")).toHaveAttribute("data-nav", "open");
    const selectedRow = await within(panel).findByRole("button", { name: "04_commercial_assessment.md" });
    expect(selectedRow).toHaveAttribute("data-selected", "true");

    await user.click(screen.getByRole("link", { name: "Screenshot" }));
    const image = await within(panel).findByRole("img", { name: "images/my shot.PNG" });
    expect(image).toHaveAttribute("src", "/api/files/media?path=images%2Fmy+shot.PNG&folder=%2Fworkspace");
    await user.click(within(panel).getByRole("button", { name: "Actual size" }));
    expect(within(panel).getByRole("button", { name: "Fit to panel" })).toBeInTheDocument();
    expect(fetchWorkspaceFilePreview).not.toHaveBeenCalledWith("/workspace", "images/my shot.PNG");

    const absoluteLink = screen.getByRole("link", { name: "Full link" });
    act(() => absoluteLink.focus());
    await user.keyboard("{Enter}");
    expect(await within(panel).findByRole("heading", { name: "Pilot criteria overview" })).toBeInTheDocument();
  });

  it("jumps to the linked line and shows markdown source until a tree pick", async () => {
    const user = userEvent.setup();
    const { TimelineEntry } = await import("./TimelineEntry");
    sessionTimelineMock.mockImplementation(({ items }) =>
      items.map((item) => item.kind === "message" ? <TimelineEntry key={item.itemId} item={item} /> : null),
    );
    const path = "docs/plan.md";
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord(),
      active_live_session: null,
      history_items: [{
        item_id: "msg-plan",
        message_id: "msg-plan",
        role: "assistant",
        content: `See [scope](${path}:2-3).`,
        markdown: true,
        part_ids: { content: "part-plan", file_paths: [], image_attachments: [] },
        file_paths: [],
        image_attachments: [],
        historical: true,
        created_at: "2026-11-20T09:55:38Z",
      }],
    });
    vi.mocked(fetchWorkspaceFileTree).mockResolvedValue({
      items: [{ path, kind: "file" }],
      scan_status: "ready",
      is_stale: false,
      file_count: 1,
      index_generation: "test-generation",
      index_revision: 1,
      truncated: false,
      search_approximated: false,
      error: null,
    });
    vi.mocked(fetchWorkspaceFilePreview).mockResolvedValue({
      path,
      content: "# Plan\nScope line\nMore scope\nDone",
      size_bytes: 33,
      truncated: false,
      error: null,
    });
    renderSessionRoute("/sessions/session-1");

    expect(fireEvent.click(await screen.findByRole("link", { name: "scope" }))).toBe(false);
    const panel = await findWorkspacePanel();
    const preview = await within(panel).findByRole("region", { name: "File preview" });
    await waitFor(() => expect(preview.querySelectorAll("[data-target]")).toHaveLength(2));
    expect(preview).toHaveTextContent("plan.md:2-3");
    expect([...preview.querySelectorAll("[data-target]")].map((line) => line.textContent))
      .toEqual(["Scope line", "More scope"]);
    expect(within(preview).queryByRole("heading", { name: "Plan" })).not.toBeInTheDocument();

    await user.keyboard("e");
    await user.click(await within(panel).findByRole("button", { name: "plan.md" }));
    expect(await within(panel).findByRole("heading", { name: "Plan" })).toBeInTheDocument();
    expect(panel.querySelector("[data-target]")).toBeNull();
  });

  it("renders markdown file previews as markdown", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchWorkspaceFilePreview).mockResolvedValueOnce({
      path: "README.md",
      content: "# Project title\n\n- First item\n\n`inline code`\n",
      size_bytes: 44,
      truncated: false,
      error: null,
    });
    renderSessionRoute("/sessions/session-1");

    await user.click(await screen.findByRole("button", { name: "Open workspace panel" }));
    await user.click(await screen.findByRole("button", { name: "README.md" }));

    await waitFor(() => {
      expect(fetchWorkspaceFilePreview).toHaveBeenCalledWith("/workspace", "README.md");
    });
    expect(
      await screen.findByRole("heading", { name: "Project title", level: 1 }),
    ).toBeInTheDocument();
    expect(screen.getByText("First item")).toBeInTheDocument();
    expect(screen.queryByText("# Project title")).not.toBeInTheDocument();
  });

  it("refetches the file tree while the workspace scan is still running", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchWorkspaceFileTree)
      .mockResolvedValueOnce({
        items: [],
        scan_status: "scanning",
        is_stale: false,
        file_count: 0,
        index_generation: "test-generation",
        index_revision: 0,
        truncated: false,
        search_approximated: false,
        error: null,
      })
      .mockResolvedValueOnce({
        items: [{ path: "src/app.ts", kind: "file" }],
        scan_status: "ready",
        is_stale: false,
        file_count: 1,
        index_generation: "test-generation",
        index_revision: 1,
        truncated: false,
        search_approximated: false,
        error: null,
      });
    renderSessionRoute("/sessions/session-1");

    await user.click(await screen.findByRole("button", { name: "Open workspace panel" }));
    expect(await screen.findByLabelText("Loading files")).toBeInTheDocument();

    await waitFor(() => {
      expect(fetchWorkspaceFileTree).toHaveBeenCalledTimes(2);
    }, { timeout: 2500 });
    expect(await screen.findByRole("button", { name: "src" })).toBeInTheDocument();
  });

  it("refreshes the open file tree once when the active session ends", async () => {
    const user = userEvent.setup();
    const { queryClient } = renderSessionRoute("/sessions/session-1");

    await user.click(await screen.findByRole("button", { name: "Open workspace panel" }));
    vi.mocked(refreshWorkspaceFileTree).mockClear();

    act(() => {
      useSessionStore.setState((state) => {
        const session = state.sessionsByKey["session:session-1"];
        return {
          sessionsByKey: {
            ...state.sessionsByKey,
            "session:session-1": {
              ...session,
              liveSessionId: "live-ended",
              sessionEnded: true,
            },
          },
        };
      });
    });

    await waitFor(() => {
      expect(refreshWorkspaceFileTree).toHaveBeenCalledTimes(1);
    });
    expect(queryClient.getQueryData(["workspace-file-tree", "/workspace"])).toEqual({
      items: [{ path: "src/app.ts", kind: "file" }],
      scan_status: "ready",
      is_stale: false,
      file_count: 1,
      index_generation: "test-generation",
      index_revision: 1,
      truncated: false,
      search_approximated: false,
      error: null,
    });

    act(() => {
      useSessionStore.setState((state) => ({
        sessionsByKey: {
          ...state.sessionsByKey,
          "session:session-1": {
            ...state.sessionsByKey["session:session-1"],
            sessionEnded: true,
          },
        },
      }));
    });

    expect(refreshWorkspaceFileTree).toHaveBeenCalledTimes(1);
  });
});
