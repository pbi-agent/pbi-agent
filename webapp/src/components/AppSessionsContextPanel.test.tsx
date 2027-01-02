import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { act, screen, waitFor, within } from "@testing-library/react";
import { renderWithProviders } from "../test/render";
import { useTaskEvents } from "../hooks/useTaskEvents";
import { SessionAttentionContext, useSessionAttention } from "../hooks/useSessionAttention";
import { AppSessionsContextPanel } from "./AppSessionsContextPanel";
import { Toaster } from "./ui/sonner";
import type { SessionRecord } from "../types";

const mocks = vi.hoisted(() => ({
  fetchSessions: vi.fn(),
  switchWorkspace: vi.fn(),
  updateSession: vi.fn(),
  deleteSession: vi.fn(),
  forkSession: vi.fn(),
  fetchSessionDetail: vi.fn(),
}));

vi.mock("../api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api")>();
  return {
    ...actual,
    fetchSessions: mocks.fetchSessions,
    switchWorkspace: mocks.switchWorkspace,
    updateSession: mocks.updateSession,
    deleteSession: mocks.deleteSession,
    forkSession: mocks.forkSession,
    fetchSessionDetail: mocks.fetchSessionDetail,
  };
});

function makeSession(overrides: Partial<SessionRecord> = {}): SessionRecord {
  return {
    session_id: "session-1",
    directory: "/workspace",
    provider: "openai",
    provider_id: "openai-main",
    model: "gpt-5.4",
    profile_id: "analysis",
    previous_id: null,
    title: "Planning session",
    total_tokens: 0,
    input_tokens: 0,
    output_tokens: 0,
    cost_usd: 0,
    created_at: "2026-04-16T10:00:00Z",
    updated_at: "2026-04-16T10:00:00Z",
    ...overrides,
  };
}

function renderPanel(route = "/board") {
  return renderWithProviders(
    <><Toaster /><Routes>
      <Route path="/board" element={<AppSessionsContextPanel />} />
      <Route
        path="/sessions/:sessionId"
        element={<AppSessionsContextPanel />}
      />
      <Route path="/sessions" element={<AppSessionsContextPanel />} />
    </Routes></>,
    { route },
  );
}

describe("AppSessionsContextPanel", () => {
  beforeEach(() => {
    window.localStorage.clear();
    mocks.fetchSessions.mockResolvedValue([makeSession()]);
    mocks.updateSession.mockResolvedValue(makeSession({ title: "Renamed" }));
    mocks.deleteSession.mockResolvedValue(undefined);
  });

  afterEach(() => {
    vi.clearAllMocks();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("marks only unseen completions, clearing them on view, focus or resumed work", async () => {
    const user = userEvent.setup();
    const focus = vi.spyOn(document, "hasFocus").mockReturnValue(true);
    let source: EventSource;
    vi.stubGlobal("EventSource", class {
      constructor() { source = this as unknown as EventSource; }
      close() {}
    });
    function Panel() {
      const { unread, onTurnActivity } = useSessionAttention("workspace");
      useTaskEvents("workspace", undefined, onTurnActivity);
      return (
        <SessionAttentionContext value={unread}>
          <AppSessionsContextPanel />
        </SessionAttentionContext>
      );
    }
    let seq = 0;
    function emit(type: "turn_activity" | "live_session_updated", status: string) {
      const session = { session_id: "session-1", live_session_id: "live" };
      act(() => {
        source.onmessage?.(new MessageEvent("message", { data: JSON.stringify({
          seq: ++seq,
          created_at: new Date().toISOString(),
          type,
          payload: type === "turn_activity"
            ? { ...session, activity: status }
            : { live_session: { ...session, status } },
        }) }));
      });
    }
    mocks.fetchSessions.mockResolvedValue([makeSession({ status: "waiting_for_input" })]);
    const { queryClient } = renderWithProviders(<Panel />, { route: "/sessions/other" });
    queryClient.setQueryData(["bootstrap"], { workspace_key: "/Workspace" });
    const dot = () => screen.queryByLabelText("Unread session completion");
    await screen.findByText("Planning session");
    expect(dot()).toBeNull();
    emit("live_session_updated", "waiting_for_input");
    expect(dot()).toBeNull();
    emit("turn_activity", "completed");
    expect(dot()).toBeInTheDocument();
    emit("live_session_updated", "running");
    expect(dot()).toBeInTheDocument();
    emit("turn_activity", "running");
    expect(dot()).toBeNull();
    emit("turn_activity", "completed");
    expect(dot()).toBeInTheDocument();
    await user.click(screen.getByText("Planning session"));
    // Opening a session is asynchronous, so the dot clears after navigation.
    await waitFor(() => expect(dot()).toBeNull());
    expect(mocks.switchWorkspace).not.toHaveBeenCalled();
    emit("turn_activity", "completed");
    expect(dot()).toBeNull();
    focus.mockReturnValue(false);
    emit("turn_activity", "completed");
    expect(dot()).toBeInTheDocument();
    focus.mockReturnValue(true);
    act(() => { window.dispatchEvent(new Event("focus")); });
    expect(dot()).toBeNull();
    await user.click(screen.getByRole("button", { name: "New" }));
    expect(dot()).toBeNull();
  });

  it("renders the sessions list with the Sessions section header", async () => {
    renderPanel();

    expect(
      await screen.findByRole("heading", { name: "Sessions" }),
    ).toBeInTheDocument();
    await screen.findByText("Planning session");
  });

  it("switches workspace before activating a foreign session", async () => {
    const user = userEvent.setup();
    const { queryClient } = renderPanel();
    queryClient.setQueryData(["bootstrap"], { workspace_key: "/other" });
    queryClient.setQueryData(["session", "prior"], {});
    mocks.switchWorkspace.mockRejectedValueOnce(new Error("Missing folder"))
      .mockResolvedValueOnce({ bootstrap: { workspace_key: "/workspace" } });
    await user.click(await screen.findByText("Planning session"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Missing folder");
    expect(queryClient.getQueryData(["session", "prior"])).toEqual({});
    await user.click(screen.getByText("Planning session"));
    await waitFor(() => expect(screen.getByText("Planning session").closest("[data-active]")).not.toBeNull());
    expect(mocks.switchWorkspace).toHaveBeenCalledWith("/workspace");
    expect(queryClient.getQueryData(["bootstrap"])).toEqual({ workspace_key: "/workspace" });
    expect(queryClient.getQueryData(["session", "prior"])).toBeUndefined();
  });

  it("groups by local date or workspace", async () => {
    const user = userEvent.setup();
    mocks.fetchSessions.mockResolvedValue([makeSession(), makeSession({
      session_id: "second", title: "Another session", directory: "c:\\projects\\other\\",
    })]);
    renderPanel();
    await screen.findByText("Planning session");
    expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(1);
    const date = within(screen.getByRole("heading", { level: 3 })).getByRole("button");
    await user.click(date);
    expect(date).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("Planning session")).not.toBeInTheDocument();
    const groupButton = screen.getByRole("button", { name: "Group sessions" });
    await user.hover(groupButton);
    expect(await screen.findByRole("tooltip")).toHaveTextContent("Group sessions");
    await user.click(groupButton);
    expect(screen.getByRole("menuitemradio", { name: "Date" })).toBeChecked();
    await user.click(screen.getByRole("menuitemradio", { name: "Workspace" }));
    expect(screen.getByRole("heading", { name: "workspace" })).toBeVisible();
    expect(screen.getByRole("heading", { name: "other" })).toBeVisible();
    const workspace = screen.getByRole("button", { name: "workspace" });
    await user.click(workspace);
    expect(screen.queryByText("Planning session")).not.toBeInTheDocument();
    expect(screen.getByText("Another session")).toBeVisible();
    await user.click(workspace);
    expect(screen.getByText("Planning session")).toBeVisible();
  });

  it("keeps folders with the same name independently collapsible", async () => {
    const user = userEvent.setup();
    window.localStorage.setItem("session-grouping", "workspace");
    mocks.fetchSessions.mockResolvedValue([
      makeSession({ directory: "/a/project" }),
      makeSession({ directory: "/b/project", session_id: "second", title: "Another session" }),
    ]);
    renderPanel();
    const folders = await screen.findAllByRole("button", { name: "project" });
    expect(folders).toHaveLength(2);
    await user.click(screen.getByTitle("/a/project"));
    expect(screen.queryByText("Planning session")).not.toBeInTheDocument();
    expect(screen.getByText("Another session")).toBeVisible();
  });

  it("loads 50 sessions at a time and resets pagination for search", async () => {
    const user = userEvent.setup();
    const sessions = Array.from({ length: 52 }, (_, i) => makeSession({
      session_id: `s-${i}`, title: `Title ${i}`,
    }));
    type Page = { query: string; offset: number; limit: number };
    mocks.fetchSessions.mockImplementation(({ query, offset, limit }: Page) => Promise.resolve(
      sessions.filter((session) => session.title.includes(query)).slice(offset, offset + limit),
    ));
    renderPanel();
    expect(await screen.findByText("Title 49")).toBeVisible();
    expect(screen.queryByText("Title 50")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Load more" }));
    expect(await screen.findByText("Title 51")).toBeVisible();
    expect(screen.getAllByRole("link")).toHaveLength(52);
    expect(screen.queryByRole("button", { name: "Load more" })).toBeNull();
    await user.type(screen.getByRole("searchbox"), "51");
    await waitFor(() => expect(screen.getAllByRole("link")).toHaveLength(1));
    expect(screen.getByText("Title 51")).toBeVisible();
    await user.clear(screen.getByRole("searchbox"));
    expect(await screen.findByRole("button", { name: "Load more" })).toBeVisible();
    expect(screen.queryByText("Title 51")).toBeNull();
  });

  it("refetches sessions with the typed search query", async () => {
    const user = userEvent.setup();
    mocks.fetchSessions.mockImplementation(({ query } = {}) =>
      Promise.resolve(query ? [] : [makeSession()]),
    );
    renderPanel();

    await user.type(await screen.findByRole("searchbox", { name: "Search sessions" }), "roadmap");

    await waitFor(() => {
      expect(mocks.fetchSessions).toHaveBeenCalledWith({ query: "roadmap", scope: "global", pinsFirst: true, limit: 51, offset: 0 });
    });
    expect(await screen.findByText("No matching sessions")).toBeInTheDocument();
  });

  it.each(["date", "workspace"])("moves a session exclusively between Pinned and its %s group", async (mode) => {
    localStorage.setItem("session-grouping", mode);
    const user = userEvent.setup();
    let session = makeSession({ updated_at: new Date().toISOString() });
    mocks.fetchSessions.mockImplementation(() => Promise.resolve([session]));
    mocks.updateSession.mockImplementation((_id: string, change: { pinned: boolean }) => {
      session = { ...session, ...change };
      return Promise.resolve(session);
    });
    renderPanel();
    const group = mode === "date" ? "Today" : "workspace";
    const actions = () => screen.getByRole("button", { name: "Open actions for Planning session" });
    expect(await screen.findByText(group)).toBeInTheDocument();
    expect(screen.queryByText("Pinned")).toBeNull();
    await user.click(actions());
    await user.click(screen.getByRole("menuitem", { name: "Pin" }));
    expect(await screen.findByText("Pinned")).toBeInTheDocument();
    expect(screen.queryByText(group)).toBeNull();
    expect(screen.getAllByText(session.title)).toHaveLength(1);
    expect(mocks.updateSession).toHaveBeenCalledWith(session.session_id, { pinned: true }, "global");
    await user.click(actions());
    await user.click(screen.getByRole("menuitem", { name: "Unpin" }));
    expect(await screen.findByText(group)).toBeInTheDocument();
    expect(screen.queryByText("Pinned")).toBeNull();
    expect(screen.getAllByText(session.title)).toHaveLength(1);
  });

  it("keeps the original group if pinning fails", async () => {
    const user = userEvent.setup();
    mocks.updateSession.mockRejectedValueOnce(new Error("Pin failed"));
    renderPanel();
    await user.click(await screen.findByRole("button", { name: "Open actions for Planning session" }));
    await user.click(screen.getByRole("menuitem", { name: "Pin" }));
    expect(await screen.findByText("Pin failed")).toBeInTheDocument();
    expect(screen.getByText("Planning session")).toBeInTheDocument();
    expect(screen.queryByText("Pinned")).toBeNull();
  });

  it("renames a session in a dialog", async () => {
    const user = userEvent.setup();
    renderPanel();

    await user.click(
      await screen.findByRole("button", {
        name: "Open actions for Planning session",
      }),
    );
    await user.click(await screen.findByRole("menuitem", { name: "Rename" }));

    const input = screen.getByLabelText("Session title");
    await user.clear(input);
    await user.type(input, "Renamed");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(mocks.updateSession).toHaveBeenCalledWith("session-1", {
        title: "Renamed",
      }, "global");
    });
  });

  it("opens the delete confirmation dialog from the row menu", async () => {
    const user = userEvent.setup();
    renderPanel();

    await user.click(
      await screen.findByRole("button", {
        name: "Open actions for Planning session",
      }),
    );
    await user.click(await screen.findByRole("menuitem", { name: /delete/i }));

    expect(
      await screen.findByRole("heading", { name: /delete session/i }),
    ).toBeInTheDocument();
  });

  it("forks a whole session of another workspace and goes there", async () => {
    const user = userEvent.setup();
    mocks.forkSession.mockResolvedValue(makeSession({ session_id: "fork-1" }));
    mocks.switchWorkspace.mockResolvedValue({ bootstrap: { workspace_key: "/workspace" } });
    renderPanel();
    await user.click(await screen.findByRole("button", { name: "Open actions for Planning session" }));
    // A new window would pull this one to the other workspace.
    expect(screen.queryByRole("menuitem", { name: "Open in new window" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("menuitem", { name: "Fork" }));
    expect(mocks.forkSession).toHaveBeenCalledExactlyOnceWith("session-1", undefined, "global");
    await waitFor(() => expect(mocks.switchWorkspace).toHaveBeenCalledWith("/workspace"));
  });

  it("tells why a session cannot be forked", async () => {
    const user = userEvent.setup();
    mocks.forkSession.mockRejectedValue(new Error("This session has no messages to fork."));
    renderPanel();
    await user.click(await screen.findByRole("button", { name: "Open actions for Planning session" }));
    await user.click(screen.getByRole("menuitem", { name: "Fork" }));
    expect(await screen.findByText("This session has no messages to fork.")).toBeInTheDocument();
  });

  it("copies a saved session without opening it, and leaves out what needs it open", async () => {
    const user = userEvent.setup();
    const copied = vi.spyOn(navigator.clipboard, "writeText");
    mocks.fetchSessionDetail.mockResolvedValue({ history_items: [
      { item_id: "1", role: "user", content: "Plan it", markdown: false },
      { item_id: "2", role: "assistant", content: "Done.", markdown: true },
    ] });
    renderPanel();
    await user.click(await screen.findByRole("button", { name: "Open actions for Planning session" }));
    for (const name of ["Conversation outline", "Find in chat", "Print"]) {
      expect(screen.queryByRole("menuitem", { name })).not.toBeInTheDocument();
    }
    await user.click(screen.getByRole("menuitem", { name: "Copy as Markdown" }));
    await waitFor(() => expect(copied).toHaveBeenCalledWith("# Planning session\n\n## You\n\nPlan it\n\n## Agent\n\nDone.\n"));
    expect(mocks.fetchSessionDetail).toHaveBeenCalledWith("session-1", "global");
  });

  it("starts the copy during the click, before the session has loaded", async () => {
    const user = userEvent.setup();
    const items: Record<string, Promise<Blob>>[] = [];
    vi.stubGlobal("ClipboardItem", class { constructor(data: Record<string, Promise<Blob>>) { items.push(data); } });
    const write = vi.spyOn(navigator.clipboard, "write").mockResolvedValue();
    let load: (detail: unknown) => void = () => undefined;
    mocks.fetchSessionDetail.mockReturnValue(new Promise((resolve) => { load = resolve; }));
    renderPanel();
    await user.click(await screen.findByRole("button", { name: "Open actions for Planning session" }));
    await user.click(screen.getByRole("menuitem", { name: "Copy as Markdown" }));
    expect(write).toHaveBeenCalledOnce();
    load({ history_items: [{ item_id: "1", role: "user", content: "Plan it", markdown: false }] });
    expect((await items[0]["text/plain"]).size).toBe("# Planning session\n\n## You\n\nPlan it\n".length);
  });
});
