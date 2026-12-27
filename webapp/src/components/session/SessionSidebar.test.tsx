import userEvent from "@testing-library/user-event";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { TooltipProvider } from "../ui/tooltip";
import { SessionSidebar } from "./SessionSidebar";
import type { SessionRecord } from "../../types";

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

function renderSidebar(overrides: Partial<Parameters<typeof SessionSidebar>[0]> = {}) {
  const props = {
    sessions: [makeSession()],
    isLoading: false,
    activeSessionId: null,
    onNewSession: vi.fn(),
    onResumeSession: vi.fn(),
    onUpdateSession: vi.fn().mockResolvedValue(undefined),
    onTogglePin: vi.fn(),
    onDeleteSession: vi.fn(),
    searchQuery: "",
    onSearchQueryChange: vi.fn(),
    ...overrides,
  };
  render(
    <MemoryRouter>
      <TooltipProvider>
        <SessionSidebar {...props} />
      </TooltipProvider>
    </MemoryRouter>,
  );
  return props;
}

describe("SessionSidebar", () => {
  it("keeps pinned sessions collapsible without a filled section label", async () => {
    const user = userEvent.setup();
    renderSidebar({ sessions: [makeSession({ pinned: true })] });
    const label = screen.getByRole("button", { name: "Pinned", expanded: true });
    expect(label.className).not.toContain("bg-");
    await user.click(label);
    expect(screen.queryByText("Planning session")).toBeNull();
    await user.click(label);
    expect(screen.getByText("Planning session")).toBeVisible();
  });

  it("updates local Today and Yesterday headings across midnight", () => {
    vi.useFakeTimers();
    try {
      vi.setSystemTime(new Date(2026, 0, 1, 23, 59, 59));
      const previous = new Date(2025, 11, 31, 23, 59);
      renderSidebar({ sessions: [
        makeSession({ updated_at: new Date().toISOString() }),
        makeSession({ session_id: "second", updated_at: previous.toISOString() }),
      ] });
      const today = screen.getByRole("button", { name: "Today" });
      const yesterday = screen.getByRole("button", { name: "Yesterday" });
      act(() => { vi.advanceTimersByTime(1000); });
      expect(today).toHaveTextContent("Yesterday");
      expect(yesterday).toHaveTextContent(previous.toLocaleDateString("en-US"));
    } finally {
      vi.useRealTimers();
    }
  });

  it("renders the session list header with a New Session action", async () => {
    const user = userEvent.setup();
    const props = renderSidebar();

    expect(screen.getByRole("heading", { name: "Sessions" })).toBeInTheDocument();
    const newButton = screen.getByRole("button", { name: /new/i });
    await user.click(newButton);
    expect(props.onNewSession).toHaveBeenCalledTimes(1);
  });

  it("shows the new session keyboard shortcut in the New button tooltip", async () => {
    const user = userEvent.setup();
    renderSidebar();

    const newButton = screen.getByRole("button", { name: /new/i });
    expect(newButton).toHaveAttribute("aria-keyshortcuts", "Ctrl+Shift+O");
    await user.hover(newButton);
    const tooltip = await screen.findByRole("tooltip");
    expect(tooltip).toHaveTextContent("New session");
    expect(tooltip).toHaveTextContent("Ctrl+Shift+O");
  });

  it("shows the full title in a tooltip only when the title is truncated", async () => {
    const user = userEvent.setup();
    renderSidebar();

    const title = screen.getByText("Planning session");
    await user.hover(title);
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
    await user.unhover(title);

    Object.defineProperty(title, "scrollWidth", { configurable: true, value: 400 });
    Object.defineProperty(title, "clientWidth", { configurable: true, value: 200 });
    await user.hover(title);
    expect(await screen.findByRole("tooltip")).toHaveTextContent("Planning session");
  });

  it("fades in a title that changes for the same session, but not on first render", () => {
    const props = {
      isLoading: false,
      activeSessionId: null,
      onNewSession: vi.fn(),
      onResumeSession: vi.fn(),
      onUpdateSession: vi.fn().mockResolvedValue(undefined),
      onTogglePin: vi.fn(),
      onDeleteSession: vi.fn(),
      searchQuery: "",
      onSearchQueryChange: vi.fn(),
    };
    const tree = (title: string) => (
      <MemoryRouter>
        <TooltipProvider>
          <SessionSidebar {...props} sessions={[makeSession({ title })]} />
        </TooltipProvider>
      </MemoryRouter>
    );
    const { rerender } = render(tree("fix the login bug please, it breaks"));

    expect(screen.getByText("fix the login bug please, it breaks")).not.toHaveAttribute(
      "data-text-transition",
    );

    rerender(tree("Fix login bug"));

    const generated = screen.getByText("Fix login bug");
    expect(generated).toHaveAttribute("data-text-transition");
    expect(generated).toHaveClass("animate-in", "fade-in-0");
    expect(screen.queryByText("fix the login bug please, it breaks")).not.toBeInTheDocument();
  });

  it("renders a session search box and forwards edits", () => {
    const props = renderSidebar();

    const search = screen.getByRole("searchbox", { name: "Search sessions" });
    fireEvent.change(search, { target: { value: "roadmap" } });

    expect(props.onSearchQueryChange).toHaveBeenCalledWith("roadmap");
  });

  it("clears the session search from the styled clear button", async () => {
    const user = userEvent.setup();
    const props = renderSidebar({ searchQuery: "roadmap" });

    const search = screen.getByRole("searchbox", { name: "Search sessions" });
    await user.click(screen.getByRole("button", { name: "Clear session search" }));

    expect(props.onSearchQueryChange).toHaveBeenCalledWith("");
    expect(search).toHaveFocus();
  });

  it("renders a searched empty state", () => {
    renderSidebar({ sessions: [], searchQuery: "missing" });

    expect(screen.getByText("No matching sessions")).toBeInTheDocument();
    expect(screen.getByText("Try a different search term")).toBeInTheDocument();
  });

  it("does not render primary navigation links (those live in the shared app sidebar)", () => {
    renderSidebar();

    expect(screen.queryByRole("link", { name: "Kanban" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Observability" })).toBeNull();
  });

  it("resumes the matching session when its card is clicked", async () => {
    const user = userEvent.setup();
    const props = renderSidebar();

    await user.click(screen.getByText("Planning session"));
    expect(props.onResumeSession).toHaveBeenCalledWith("session-1");
  });

  it("renders the session card as a link to support browser tab actions", () => {
    renderSidebar();

    expect(screen.getByRole("link", { name: /Planning session/i })).toHaveAttribute(
      "href",
      "/sessions/session-1",
    );
  });

  it("shows only the title in a session row", () => {
    const session = makeSession({ title: "Quarterly report" });
    renderSidebar({ sessions: [session] });

    expect(screen.getByRole("link", { name: "Quarterly report" })).toHaveTextContent(/^Quarterly report$/);
    expect(screen.queryByText(session.model)).not.toBeInTheDocument();
  });

  it.each(["starting", "running"] as const)(
    "shows a processing spinner for %s sessions",
    (status) => {
      renderSidebar({ sessions: [makeSession({ status })] });

      expect(
        screen.getByRole("status", { name: "Session processing" }),
      ).toBeInTheDocument();
    },
  );

  it.each([
    "waiting_for_input",
    "idle",
    "ended",
    "failed",
    "stale",
    undefined,
  ] as const)("does not show a processing spinner for %s sessions", (status) => {
    renderSidebar({ sessions: [makeSession(status ? { status } : {})] });

    expect(screen.queryByRole("status", { name: "Session processing" })).toBeNull();
  });

  it("keeps the actions menu separate from session navigation", async () => {
    const user = userEvent.setup();
    const props = renderSidebar();

    await user.click(screen.getByRole("button", { name: "Open actions for Planning session" }));
    expect(props.onResumeSession).not.toHaveBeenCalled();

    await user.click(await screen.findByRole("menuitem", { name: /delete/i }));

    expect(props.onDeleteSession).toHaveBeenCalledWith(props.sessions[0]);
    expect(props.onResumeSession).not.toHaveBeenCalled();
  });

  it("opens the edit action and saves a changed title", async () => {
    const user = userEvent.setup();
    const props = renderSidebar();

    await user.click(screen.getByRole("button", { name: "Open actions for Planning session" }));
    await user.click(await screen.findByRole("menuitem", { name: /edit title/i }));

    const input = screen.getByLabelText("Session title");
    expect(input).toHaveValue("Planning session");
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();

    await user.clear(input);
    await user.type(input, "Updated roadmap");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(props.onUpdateSession).toHaveBeenCalledWith(
        props.sessions[0],
        "Updated roadmap",
      );
    });
  });

  it("cancels inline title editing without saving", async () => {
    const user = userEvent.setup();
    const props = renderSidebar();

    await user.click(screen.getByRole("button", { name: "Open actions for Planning session" }));
    await user.click(await screen.findByRole("menuitem", { name: /edit title/i }));
    await user.clear(screen.getByLabelText("Session title"));
    await user.type(screen.getByLabelText("Session title"), "Discard me");
    await user.click(screen.getByRole("button", { name: "Cancel" }));

    expect(props.onUpdateSession).not.toHaveBeenCalled();
    expect(screen.queryByLabelText("Session title")).toBeNull();
    expect(screen.getByText("Planning session")).toBeInTheDocument();
  });

  it("keeps save disabled for blank titles", async () => {
    const user = userEvent.setup();
    renderSidebar();

    await user.click(screen.getByRole("button", { name: "Open actions for Planning session" }));
    await user.click(await screen.findByRole("menuitem", { name: /edit title/i }));
    await user.clear(screen.getByLabelText("Session title"));
    await user.type(screen.getByLabelText("Session title"), "   ");

    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });
});
