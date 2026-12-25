import {
  setupSessionPage,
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
  fetchWorkspaceFilePreview,
  fetchWorkspaceFileTree,
  refreshWorkspaceFileTree,
} from "../../api";
import { useSidebarStore } from "../../hooks/useSidebar";
import { createEmptySessionState, getSavedSessionKey, useSessionStore } from "../../store";
import type { SessionDetailPayload } from "../../types";

describe("SessionPage", () => {
  setupSessionPage();

  it("shows a Todo shortcut only when the workspace has a TODO.md and opens it", async () => {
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

    const statusLine = getStatusLine();
    const toggle = await within(statusLine).findByRole("button", { name: "Open Todo" });
    expect(toggle).toHaveAttribute("data-status-control", "todo");
    expect(toggle).toHaveAttribute("aria-keyshortcuts", "Alt+Shift+T");
    await waitFor(() => expect(getReadout(toggle)).toHaveTextContent("1/2"));
    await user.click(toggle);

    const panel = await screen.findByRole("complementary", { name: "Todo" });
    expect(await within(panel).findByText("Next item")).toBeInTheDocument();
    expect(fetchWorkspaceFilePreview).toHaveBeenCalledWith("TODO.md");
    expect(within(statusLine).getByRole("button", { name: "Close Todo" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    // Opening another side panel replaces the Todo panel, like the other tabs.
    await user.click(within(statusLine).getByRole("button", { name: "Open terminal" }));
    expect(screen.queryByRole("complementary", { name: "Todo" })).not.toBeInTheDocument();

    await user.keyboard("{Alt>}{Shift>}T{/Shift}{/Alt}");
    expect(await screen.findByRole("complementary", { name: "Todo" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Close Todo panel" }));
    await waitFor(() => {
      expect(screen.queryByRole("complementary", { name: "Todo" })).not.toBeInTheDocument();
    });
  });

  it("updates the read-only branch with workspace refreshes and hides it outside Git", async () => {
    useSidebarStore.setState({ isOpen: false });
    const tree = await fetchWorkspaceFileTree();
    vi.mocked(fetchWorkspaceFileTree).mockResolvedValue({ ...tree, git_repository: true, git_branch: "feature/chat" });
    const { queryClient } = renderSessionRoute("/sessions/session-1");
    const statusLine = within(getStatusLine());
    expect(await statusLine.findByLabelText("Current branch: feature/chat")).toBeInTheDocument();
    vi.mocked(fetchWorkspaceFileTree).mockResolvedValue({ ...tree, git_repository: true, git_detached_head: "abc1234567" });
    await act(async () => { await queryClient.invalidateQueries({ queryKey: ["workspace-file-tree"] }); });
    expect(await statusLine.findByText("Detached at abc1234")).toBeInTheDocument();
    expect(screen.queryAllByText("feature/chat")).toHaveLength(0);
    vi.mocked(fetchWorkspaceFileTree).mockResolvedValue({ ...tree, git_repository: false });
    await act(async () => { await queryClient.invalidateQueries({ queryKey: ["workspace-file-tree"] }); });
    await waitFor(() => expect(screen.queryAllByText("Detached at abc1234")).toHaveLength(0));
  });

  it("updates the Todo progress on tree refreshes while the explorer stays closed", async () => {
    const setTodo = (content: string) => {
      vi.mocked(fetchWorkspaceFilePreview).mockResolvedValue({
        path: "TODO.md", content, size_bytes: content.length, truncated: false, error: null,
      });
    };
    vi.mocked(fetchWorkspaceFileTree).mockResolvedValue({
      ...await fetchWorkspaceFileTree(),
      items: [{ path: "TODO.md", kind: "file" }],
    });
    setTodo("- [x] One\n- [ ] Two\n- [ ] Three\n");
    const { queryClient } = renderSessionRoute("/sessions/session-1");
    const toggle = await screen.findByRole("button", { name: "Open Todo" });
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

  it("hides the Todo shortcut when the workspace has no TODO.md", async () => {
    renderSessionRoute("/sessions/session-1");

    const statusLine = getStatusLine();
    await within(statusLine).findByRole("button", { name: /workspace explorer/i });
    await waitFor(() => {
      expect(fetchWorkspaceFileTree).toHaveBeenCalled();
    });
    expect(within(statusLine).queryByRole("button", { name: "Open Todo" })).not.toBeInTheDocument();
    expect(fetchWorkspaceFilePreview).not.toHaveBeenCalled();
  });

  it("names the workspace in the status line only while the sidebar is collapsed", async () => {
    renderSessionRoute("/sessions/session-1");

    const statusLine = getStatusLine();
    const sidebar = screen.getByRole("complementary", { name: "Application sidebar" });
    expect(await within(sidebar).findByText("workspace/demo")).toBeInTheDocument();
    expect(within(statusLine).queryByText("workspace/demo")).not.toBeInTheDocument();

    act(() => {
      useSidebarStore.setState({ isOpen: false });
    });

    const workspaceLabel = await within(statusLine).findByText("workspace/demo");
    expect(workspaceLabel.closest("[data-status-workspace]")).toBeInTheDocument();
    expect(workspaceLabel).toHaveAccessibleName("Switch workspace");
    expect(workspaceLabel.closest('[data-slot="badge"]')).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Expand sidebar" })).toBeInTheDocument();
    expect(within(sidebar).queryByText("workspace/demo")).not.toBeInTheDocument();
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
    await within(getStatusLine()).findByRole("button", { name: "Open terminal" });
    expect(screen.queryByRole("heading", { level: 1 })).not.toBeInTheDocument();
    expect(screen.queryByText("Untitled session")).not.toBeInTheDocument();
    unmount();

    renderSessionRoute("/sessions");
    await within(getStatusLine()).findByRole("button", { name: "Open terminal" });
    expect(screen.queryByRole("heading", { level: 1 })).not.toBeInTheDocument();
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

  it("keeps the workspace explorer closed by default and toggles the sidebar", async () => {
    const user = userEvent.setup();
    renderSessionRoute("/sessions/session-1");

    const toggle = await screen.findByRole("button", { name: "Open workspace explorer" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(toggle).toHaveAttribute("aria-keyshortcuts", "Alt+Shift+E");
    expect(screen.queryByRole("complementary", { name: "Workspace explorer" })).not.toBeInTheDocument();

    await user.click(toggle);

    const fileTreePanel = await screen.findByRole("complementary", { name: "Workspace explorer" }, { timeout: 5000 });
    expect(fileTreePanel).toBeInTheDocument();
    const fileTreeHeader = fileTreePanel.querySelector("[data-panel-header]");
    expect(fileTreeHeader).not.toBeNull();
    expect(within(fileTreeHeader as HTMLElement).getByRole("searchbox", { name: "Search files" })).toBeInTheDocument();
    const srcFolder = await screen.findByRole("button", { name: "src" });
    const readmeFile = await screen.findByRole("button", { name: "README.md" });
    expect(srcFolder.querySelector('img[data-icon-name="folder-src"]')).toBeInTheDocument();
    expect(readmeFile.querySelector('img[data-icon-name="readme"]')).toBeInTheDocument();
    expect(
      screen.queryByRole("separator", { name: "Resize file tree and preview" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "File preview" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Close workspace explorer" })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
  });

  it.each([
    ["workspace explorer", "/sessions"],
    ["background tasks", "/sessions/session-1"],
    ["terminal", "/sessions"],
  ])("keeps the chat filling its panel when toggling %s", async (panel, route) => {
    const user = userEvent.setup();
    renderSessionRoute(route);

    await screen.findByRole("button", { name: `Open ${panel}` });
    // Toggling must not remount the chat: the composer would lose its draft.
    const composerNode = screen.getByText("Composer input enabled true");

    for (let cycle = 0; cycle < 2; cycle += 1) {
      await user.click(await screen.findByRole("button", { name: `Open ${panel}` }));
      expect(screen.getByTestId("session-files")).toBeInTheDocument();
      expect(screen.getByText("Composer input enabled true")).toBe(composerNode);

      // Panel.className styles the library's inner content wrapper. It must
      // distribute height to the chat, rather than size it to its contents.
      const chatPanel = screen.getByTestId("session-main").firstElementChild;
      expect(chatPanel).toHaveClass("flex", "min-h-0", "flex-col");
      expect(chatPanel?.firstElementChild).toHaveClass("flex-1", "min-h-0", "flex-col");
      expect(screen.getByText("Composer input enabled true")).toBeInTheDocument();

      await user.click(screen.getByRole("button", { name: `Close ${panel}` }));
      expect(screen.queryByTestId("session-files")).not.toBeInTheDocument();
      expect(screen.getByText("Composer input enabled true")).toBe(composerNode);
    }
  });

  it("handles repeated external terminal requests after switching panels", async () => {
    const user = userEvent.setup();
    renderSessionRoute("/sessions/session-1");
    await screen.findByRole("button", { name: "Open terminal" });
    for (let request = 0; request < 2; request++) {
      act(() => useTerminalStore.getState().setOpen(true));
      expect(await screen.findByText("Terminal panel")).toBeInTheDocument();
      await user.click(screen.getByRole("button", { name: "Open background tasks" }));
      expect(screen.queryByText("Terminal panel")).not.toBeInTheDocument();
      expect(useTerminalStore.getState().open).toBe(false);
    }
  });

  it("keeps the right panel through exit and cancels cleanup on reopen", async () => {
    const user = userEvent.setup();
    renderSessionRoute("/sessions/session-1");
    await user.click(await screen.findByRole("button", { name: "Open background tasks" }));
    const panel = screen.getByTestId("session-files");
    let finish!: () => void;
    const finished = new Promise<void>(resolve => { finish = resolve; });
    Object.defineProperty(panel, "getAnimations", { value: () => [{ finished }] });

    await user.click(screen.getByRole("button", { name: "Close background tasks" }));
    expect(panel).toBeInTheDocument();
    expect(panel).toHaveAttribute("inert");
    expect(panel.parentElement).toHaveAttribute("data-session-split", "closed");

    await user.click(screen.getByRole("button", { name: "Open terminal" }));
    await act(async () => {
      finish();
      await finished;
    });
    expect(panel).toBeInTheDocument();
    expect(panel).not.toHaveAttribute("inert");
    expect(panel.parentElement).toHaveAttribute("data-session-split", "open");
  });

  it("expands and restores the background tasks panel without remounting the chat", async () => {
    const user = userEvent.setup();
    renderSessionRoute("/sessions/session-1");

    await user.click(await screen.findByRole("button", { name: "Open background tasks" }));
    const composerNode = screen.getByText("Composer input enabled true");

    const expand = await screen.findByRole("button", { name: "Expand background tasks panel" });
    expect(expand).toHaveAttribute("aria-pressed", "false");
    await user.click(expand);
    const restore = await screen.findByRole("button", { name: "Restore background tasks panel size" });
    expect(restore).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("Composer input enabled true")).toBe(composerNode);

    await user.click(restore);
    expect(
      await screen.findByRole("button", { name: "Expand background tasks panel" }),
    ).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByText("Composer input enabled true")).toBe(composerNode);

    // Closing drops the expansion: reopening starts at the default size.
    await user.click(screen.getByRole("button", { name: "Expand background tasks panel" }));
    await user.click(screen.getByRole("button", { name: "Close background tasks" }));
    await user.click(screen.getByRole("button", { name: "Open background tasks" }));
    expect(
      await screen.findByRole("button", { name: "Expand background tasks panel" }),
    ).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByText("Composer input enabled true")).toBe(composerNode);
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

      const toggle = await screen.findByRole("button", { name: "Open background tasks" });
      expect(getReadout(toggle)?.textContent ?? null).toBe(count);
    },
  );

  it("polls the file tree slowly while the workspace explorer is closed", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      renderSessionRoute("/sessions/session-1");
      // Flush the initial query notifications and hydration before measuring polling.
      await act(async () => { await vi.advanceTimersByTimeAsync(1); });
      await screen.findByRole("button", { name: "Open workspace explorer" });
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

  it("polls the file tree once per interval while the workspace explorer is open", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
      renderSessionRoute("/sessions/session-1");
      // Flush the initial query notifications and hydration before measuring polling.
      await act(async () => { await vi.advanceTimersByTimeAsync(1); });
      await user.click(await screen.findByRole("button", { name: "Open workspace explorer" }));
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

  it("counts changed files in the status line and opens the diff of one", async () => {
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
    renderSessionRoute("/sessions/session-1");

    const changes = await screen.findByRole("button", { name: "Workspace changes (1)" });
    expect(changes).toHaveTextContent("±1");
    await user.hover(changes);
    expect(await screen.findByRole("tooltip")).toHaveTextContent("1 changed file");

    await user.click(changes);
    await user.click(await screen.findByRole("button", { name: "Modified src/app.ts" }));
    expect(await screen.findByRole("region", { name: "File preview" })).toBeInTheDocument();
    expect(
      await screen.findByRole("button", { name: "Show changed files only (1 changed)" }),
    ).toBeInTheDocument();
  });

  it("leaves the change count out without changed files", async () => {
    const user = userEvent.setup();
    renderSessionRoute("/sessions/session-1");

    const toggle = await screen.findByRole("button", { name: "Open workspace explorer" });
    await waitFor(() => {
      expect(fetchWorkspaceFileTree).toHaveBeenCalled();
    });
    expect(screen.queryByRole("button", { name: /Workspace changes/ })).not.toBeInTheDocument();

    await user.hover(toggle);
    expect(await screen.findByRole("tooltip")).toHaveTextContent("Workspace files");
  });

  it("toggles the workspace explorer with Alt+Shift+E", async () => {
    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByRole("button", { name: "Open workspace explorer" })).toHaveAttribute(
      "aria-expanded",
      "false",
    );

    const firstShortcut = dispatchWindowKeydown({
      key: "e",
      code: "KeyE",
      altKey: true,
      shiftKey: true,
    });

    expect(firstShortcut.event.defaultPrevented).toBe(true);
    expect(firstShortcut.dispatchResult).toBe(false);
    expect(await screen.findByRole("complementary", { name: "Workspace explorer" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Close workspace explorer" })).toHaveAttribute(
      "aria-expanded",
      "true",
    );

    const secondShortcut = dispatchWindowKeydown({
      key: "e",
      code: "KeyE",
      altKey: true,
      shiftKey: true,
    });

    expect(secondShortcut.event.defaultPrevented).toBe(true);
    expect(secondShortcut.dispatchResult).toBe(false);
    expect(await screen.findByRole("button", { name: "Open workspace explorer" })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    expect(screen.queryByRole("complementary", { name: "Workspace explorer" })).not.toBeInTheDocument();
  });

  it("previews files from the auto-refreshing file tree", async () => {
    const user = userEvent.setup();
    renderSessionRoute("/sessions/session-1");

    await user.click(await screen.findByRole("button", { name: "Open workspace explorer" }));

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
      expect(fetchWorkspaceFilePreview).toHaveBeenCalledWith("src/app.ts");
    });
    expect(await screen.findByText("src/app.ts")).toBeInTheDocument();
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
    expect(screen.queryByRole("complementary", { name: "Workspace explorer" })).not.toBeInTheDocument();
    expect(fireEvent.click(link)).toBe(false);
    const explorer = await screen.findByRole("complementary", { name: "Workspace explorer" }, { timeout: 5000 });
    const preview = within(explorer).getByRole("region", { name: "File preview" });
    expect(await within(preview).findByRole("heading", { name: "Pilot criteria overview" })).toBeInTheDocument();
    expect(fetchWorkspaceFilePreview).toHaveBeenCalledWith(path);
    const selectedRow = await within(explorer).findByRole("button", { name: "04_commercial_assessment.md" });
    expect(selectedRow).toHaveAttribute("data-selected", "true");

    await user.click(within(preview).getByRole("button", { name: "Close file preview" }));
    const search = within(explorer).getByRole("searchbox", { name: "Search files" });
    await user.type(search, "no-match");
    const absoluteLink = screen.getByRole("link", { name: "Full link" });
    act(() => absoluteLink.focus());
    await user.keyboard("{Enter}");
    expect(search).toHaveValue("");
    expect(within(explorer).getByRole("region", { name: "File preview" })).toHaveTextContent(path);
    expect(within(explorer).getByRole("button", { name: "04_commercial_assessment.md" })).toHaveAttribute("data-selected", "true");

    await user.click(screen.getByRole("link", { name: "Screenshot" }));
    const image = await within(explorer).findByRole("img", { name: "images/my shot.PNG" });
    expect(image).toHaveAttribute("src", "/api/files/media?path=images%2Fmy+shot.PNG");
    await user.click(within(explorer).getByRole("button", { name: "Actual size" }));
    expect(within(explorer).getByRole("button", { name: "Fit to panel" })).toBeInTheDocument();
    expect(fetchWorkspaceFilePreview).not.toHaveBeenCalledWith("images/my shot.PNG");
  });

  it("jumps to the linked line and shows markdown source until a tree pick", async () => {
    const user = userEvent.setup();
    const scrollIntoView = vi.fn();
    Element.prototype.scrollIntoView = scrollIntoView;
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
    const explorer = await screen.findByRole("complementary", { name: "Workspace explorer" }, { timeout: 5000 });
    const preview = within(explorer).getByRole("region", { name: "File preview" });
    await waitFor(() => expect(preview.querySelectorAll("[data-line-highlight]")).toHaveLength(2));
    expect(preview).toHaveTextContent(`${path}:2-3`);
    expect([...preview.querySelectorAll("[data-line-highlight]")].map((line) => line.textContent))
      .toEqual(["Scope line", "More scope"]);
    // The tree also scrolls its selected row, independently of the preview.
    expect(scrollIntoView.mock.contexts).toContain(preview.querySelector("[data-line-highlight]"));
    expect(within(preview).queryByRole("heading", { name: "Plan" })).not.toBeInTheDocument();

    await user.click(await within(explorer).findByRole("button", { name: "plan.md" }));
    expect(await within(preview).findByRole("heading", { name: "Plan" })).toBeInTheDocument();
    expect(preview.querySelector("[data-line-highlight]")).toBeNull();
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

    await user.click(await screen.findByRole("button", { name: "Open workspace explorer" }));
    await user.click(await screen.findByRole("button", { name: "README.md" }));

    await waitFor(() => {
      expect(fetchWorkspaceFilePreview).toHaveBeenCalledWith("README.md");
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

    await user.click(await screen.findByRole("button", { name: "Open workspace explorer" }));
    expect(await screen.findByLabelText("Loading files")).toBeInTheDocument();

    await waitFor(() => {
      expect(fetchWorkspaceFileTree).toHaveBeenCalledTimes(2);
    }, { timeout: 2500 });
    expect(await screen.findByRole("button", { name: "src" })).toBeInTheDocument();
  });

  it("refreshes the open file tree once when the active session ends", async () => {
    const user = userEvent.setup();
    const { queryClient } = renderSessionRoute("/sessions/session-1");

    await user.click(await screen.findByRole("button", { name: "Open workspace explorer" }));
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
