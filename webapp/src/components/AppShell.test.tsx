import userEvent from "@testing-library/user-event";
import { act, screen, within } from "@testing-library/react";
import { vi } from "vitest";
import { renderWithProviders } from "../test/render";
import { useSettingsDialog } from "../hooks/useSettingsDialog";
import { useSidebarStore } from "../hooks/useSidebar";
import type { BootstrapPayload, ConfigBootstrapPayload } from "../types";

const mocks = vi.hoisted(() => ({
  fetchBootstrap: vi.fn(),
  fetchConfigBootstrap: vi.fn(),
}));

vi.mock("../api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api")>();
  return {
    ...actual,
    fetchBootstrap: mocks.fetchBootstrap,
    fetchConfigBootstrap: mocks.fetchConfigBootstrap,
  };
});

vi.mock("../hooks/useTaskEvents", () => ({
  useTaskEvents: () => [],
}));

vi.doMock("./session/SessionPage", () => ({
  SessionPage: () => <div>Session Page</div>,
}));

vi.doMock("./board/BoardPage", () => ({
  BoardPage: () => <div>Board Page</div>,
}));

vi.doMock("./settings/SettingsPage", () => ({
  SettingsPage: ({ onClose }: { onClose: () => void }) => <button onClick={onClose}>Settings Page</button>,
}));

vi.doMock("./dashboard/DashboardPage", () => ({
  DashboardPage: () => <div>Dashboard Page</div>,
}));

class MockEventSource {
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: (() => void) | null = null;

  constructor(readonly url: string) {}

  close = vi.fn();
}

vi.stubGlobal("EventSource", MockEventSource);
Element.prototype.scrollTo = vi.fn();

const { AppShell } = await import("./AppShell");
const { fetchBootstrap, fetchConfigBootstrap } = mocks;

function makeBootstrap(): BootstrapPayload {
  return {
    workspace_root: "/workspace/demo",
    workspace_key: "/workspace/demo",
    workspace_display_path: "/workspace/demo",
    is_sandbox: false,
    provider: null,
    provider_id: null,
    profile_id: null,
    model: null,
    reasoning_effort: null,
    supports_image_inputs: true,
    sessions: [],
    tasks: [],
    live_sessions: [],
    board_stages: [],
    hook_warnings: [],
  };
}

function makeConfigBootstrap(
  overrides: Partial<ConfigBootstrapPayload> = {},
): ConfigBootstrapPayload {
  return {
    config_revision: "rev-1",
    active_profile_id: "profile-1",
    stt_provider_id: null,
    prompt_enhancement_profile_id: null,
    maintenance: { retention_days: 30 },
    computer: { full_screen: true, blocked_apps: ["pbi-agent", "1Password"] },
    user_profile: {
      preferred_name: "",
      role: "",
      about: "",
      preferences: "",
      instructions: "",
    },
    providers: [],
    model_profiles: [
      {
        id: "profile-1",
        name: "Default",
        provider_id: "chatgpt",
        provider: { id: "chatgpt", name: "ChatGPT", kind: "chatgpt" },
        model: "gpt-5.4",
        sub_agent_model: null,
        reasoning_effort: "medium",
        reasoning_mode: null,
        max_tokens: null,
        service_tier: null,
        allowed_tools: null,
        max_tool_workers: null,
        max_retries: null,
        compact_threshold: null,
        compact_tail_turns: null,
        compact_preserve_recent_tokens: null,
        compact_tool_output_max_chars: null,
        is_active_default: true,
        resolved_runtime: {} as ConfigBootstrapPayload["model_profiles"][number]["resolved_runtime"],
      },
    ],
    commands: [],
    skills: [],
    agents: [],
    options: {
      provider_kinds: ["chatgpt"],
      reasoning_efforts: ["medium"],
      openai_reasoning_modes: [],
      openai_service_tiers: [],
      provider_metadata: {
        chatgpt: {
          label: "ChatGPT Subscription",
          description: "Uses your ChatGPT subscription account.",
          default_auth_mode: "chatgpt_account",
          auth_modes: ["chatgpt_account"],
          auth_mode_metadata: {
            chatgpt_account: {
              label: "ChatGPT account",
              account_label: "ChatGPT subscription account",
              supported_methods: ["browser", "device"],
            },
          },
          default_model: "gpt-5.4",
          default_sub_agent_model: null,
          default_responses_url: null,
          default_generic_api_url: null,
          supports_responses_url: true,
          supports_generic_api_url: false,
          supports_service_tier: true,
          supports_image_inputs: true,
          supports_model_profiles: true,
          supports_stt: false,
        },
      },
    },
    ...overrides,
  };
}

describe("AppShell", () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.mocked(fetchBootstrap).mockResolvedValue(makeBootstrap());
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(makeConfigBootstrap());
    act(() => {
      useSidebarStore.setState({ isOpen: true });
    });
  });

  afterEach(() => {
    vi.clearAllMocks();
    act(() => {
      useSettingsDialog.setState(useSettingsDialog.getInitialState());
    });
  });

  it("renders the unified sidebar with primary navigation and a settings entry", async () => {
    const user = userEvent.setup();

    renderWithProviders(<AppShell />, { route: "/board" });

    const sidebar = await screen.findByRole("complementary", { name: "Application sidebar" });
    expect(sidebar).toBeInTheDocument();

    const sidebarNav = await screen.findByRole("navigation", { name: "Primary navigation" });
    expect(sidebarNav).toHaveTextContent("Sessions");
    expect(sidebarNav).toHaveTextContent("Kanban");
    expect(sidebarNav).toHaveTextContent("Dashboard");

    expect(screen.getByRole("link", { name: "Sessions" })).toHaveAttribute("href", "/sessions");
    expect(screen.getByRole("link", { name: "Kanban" })).toHaveAttribute("href", "/board");
    expect(screen.getByRole("link", { name: "Dashboard" })).toHaveAttribute("href", "/dashboard");

    expect(screen.queryByRole("banner")).toBeNull();

    await user.click(screen.getByRole("button", { name: "Settings" }));
    expect(await screen.findByText("Settings Page")).toBeVisible();
    expect(screen.getByText("Board Page").parentElement?.closest("[inert]")).toBeTruthy();
  });

  it("keeps the session mounted across a memory request and returns to it", async () => {
    const user = userEvent.setup();
    renderWithProviders(<AppShell />, { route: "/sessions/current" });
    const session = await screen.findByText("Session Page");
    act(() => useSettingsDialog.getState().openMemory());
    await user.click(await screen.findByText("Settings Page"));
    expect(screen.getByText("Session Page")).toBe(session);
    expect(session.closest("[inert]")).toBeNull();
  });

  it("opens setup only once when profiles are missing", async () => {
    mocks.fetchConfigBootstrap.mockResolvedValue(makeConfigBootstrap({ model_profiles: [] }));
    renderWithProviders(<AppShell />, { route: "/board" });
    await userEvent.click(await screen.findByText("Settings Page"));
    expect((await screen.findByText("Board Page")).closest("[inert]")).toBeNull();
  });

  it("shows the app sidebar around dashboard pages", async () => {
    renderWithProviders(<AppShell />, { route: "/dashboard" });

    expect(await screen.findByRole("navigation", { name: "Primary navigation" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Sessions" })).toHaveAttribute("href", "/sessions");
  });

  it("links the Sessions nav item back to the last opened session", async () => {
    window.localStorage.setItem("pbi-agent.last-opened-session-id", "session-1");

    renderWithProviders(<AppShell />, { route: "/board" });

    expect(await screen.findByRole("navigation", { name: "Primary navigation" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Sessions" })).toHaveAttribute(
      "href",
      "/sessions/session-1",
    );
  });

  it("places the workspace badge in the sidebar header", async () => {
    renderWithProviders(<AppShell />, { route: "/board" });

    const sidebar = await screen.findByRole("complementary", { name: "Application sidebar" });
    const collapseButton = await screen.findByRole("button", { name: "Collapse sidebar" });
    const headerElement = collapseButton.closest('[data-sidebar-part="head"]');
    if (!(headerElement instanceof HTMLElement)) {
      throw new Error("Expected sidebar header to contain the collapse button.");
    }

    const workspaceLabel = await within(headerElement).findByText("workspace/demo");
    expect(within(headerElement).queryByText("pbi-agent")).not.toBeInTheDocument();
    expect(headerElement).toContainElement(workspaceLabel);

    const headerChildren = Array.from(headerElement.children);
    expect(headerChildren[0]).toHaveAttribute("data-sidebar-part", "brand");
    expect(headerChildren[0].querySelector('[data-sidebar-part="brand-logo"]')).toHaveAttribute(
      "src",
      "/logo.jpg",
    );
    expect(headerChildren[1]).toHaveAttribute("data-sidebar-part", "workspace-slot");
    expect(headerChildren[2]).toBe(collapseButton);

    const workspaceBadge = workspaceLabel.closest('[data-size="meta"]');
    expect(workspaceBadge).toHaveAttribute("data-variant", "secondary");
    expect(sidebar.querySelector(".app-sidebar__workspace")).toBeNull();
    expect(screen.getByRole("navigation", { name: "Primary navigation" }).previousElementSibling).toBe(
      headerElement,
    );
  });

  it("does not render the workspace badge when the sidebar is collapsed", async () => {
    act(() => {
      useSidebarStore.setState({ isOpen: false });
    });

    renderWithProviders(<AppShell />, { route: "/board" });

    const sidebar = await screen.findByRole("complementary", { name: "Application sidebar" });
    expect(screen.getByRole("button", { name: "Expand sidebar" })).toBeInTheDocument();
    expect(screen.queryByText("workspace/demo")).not.toBeInTheDocument();
    expect(sidebar.querySelector('[data-sidebar-part="workspace-slot"]')).toBeNull();
  });

  it("does not render the theme menu button in the sidebar footer", async () => {
    renderWithProviders(<AppShell />, { route: "/board" });

    await screen.findByRole("button", { name: "Settings" });
    expect(screen.queryByRole("button", { name: "Change theme" })).not.toBeInTheDocument();
  });

  it("uses the shared app tooltip surface for collapsed sidebar items", async () => {
    const user = userEvent.setup();
    act(() => {
      useSidebarStore.setState({ isOpen: false });
    });

    renderWithProviders(<AppShell />, { route: "/board" });

    const kanbanLink = await screen.findByRole("link", { name: "Kanban" });
    expect(kanbanLink).toHaveAttribute("data-collapsed", "true");

    await user.hover(kanbanLink);
    const tooltip = await screen.findByRole("tooltip");
    const tooltipSurface = tooltip.closest('[data-slot="tooltip-content"]');
    expect(tooltipSurface).toHaveAttribute("data-app-tooltip");
    expect(tooltipSurface).toHaveAttribute("data-slot", "tooltip-content");
  });

  it.each(["Control", "Meta"])("opens Settings with %s+comma and returns focus on close", async (modifier) => {
    const user = userEvent.setup();
    renderWithProviders(<AppShell />, { route: "/board" });
    const link = await screen.findByRole("link", { name: "Dashboard" });
    act(() => link.focus());
    await user.keyboard(`{${modifier}>},{/${modifier}}`);
    await user.click(await screen.findByText("Settings Page"));
    expect(link).toHaveFocus();
  });

  it("ignores plain comma and shortcuts with extra modifiers", async () => {
    const user = userEvent.setup();
    renderWithProviders(<AppShell />, { route: "/board" });
    const settings = await screen.findByRole("button", { name: "Settings" });
    expect(settings).toHaveAttribute("aria-keyshortcuts", "Control+, Meta+,");
    await user.keyboard(",{Control>}{Alt>},{/Alt}{/Control}");
    expect(screen.queryByText("Settings Page")).toBeNull();
  });

  it("restores Settings focus without reopening the collapsed sidebar tooltip", async () => {
    const user = userEvent.setup();
    act(() => {
      useSidebarStore.setState({ isOpen: false });
    });
    renderWithProviders(<AppShell />, { route: "/board" });

    const settings = await screen.findByRole("button", { name: "Settings" });
    await user.hover(settings);
    expect(await screen.findByRole("tooltip")).toHaveTextContent("Settings");
    await user.click(settings);
    await user.click(await screen.findByText("Settings Page"));

    expect(settings).toHaveFocus();
    expect(screen.queryByRole("tooltip")).toBeNull();
    await user.tab({ shift: true });
    await user.tab();
    expect(settings).toHaveFocus();
    expect(await screen.findByRole("tooltip")).toHaveTextContent("Settings");
  });

  it("shows the keyboard tooltip after closing Settings expanded and collapsing the sidebar", async () => {
    const user = userEvent.setup();
    renderWithProviders(<AppShell />, { route: "/board" });

    const expanded = await screen.findByRole("button", { name: "Settings" });
    await user.click(expanded);
    await user.click(await screen.findByText("Settings Page"));
    expect(expanded).toHaveFocus();
    await user.click(screen.getByRole("button", { name: "Collapse sidebar" }));

    act(() => {
      screen.getByRole("link", { name: "Dashboard" }).focus();
    });
    await user.tab();
    expect(screen.getByRole("button", { name: "Settings" })).toHaveFocus();
    expect(await screen.findByRole("tooltip")).toHaveTextContent("Settings");
  });

  it("opens Settings directly without mounting a workspace", async () => {
    renderWithProviders(<AppShell />, {
      route: "/settings",
    });

    expect(await screen.findByText("Settings Page")).toBeInTheDocument();
  });

  it("uses the sandbox display path in the sidebar header workspace badge", async () => {
    const user = userEvent.setup();

    vi.mocked(fetchBootstrap).mockResolvedValue({
      ...makeBootstrap(),
      workspace_root: "/workspace/d0918d973e2e241d",
      workspace_key: "/Users/ada/project",
      workspace_display_path: "/Users/ada/project",
      is_sandbox: true,
    });

    renderWithProviders(<AppShell />, { route: "/board" });

    const workspaceLabel = await screen.findByText("Sandbox: ada/project");
    const collapseButton = screen.getByRole("button", { name: "Collapse sidebar" });
    const header = collapseButton.closest('[data-sidebar-part="head"]') as HTMLElement;
    expect(header).toContainElement(workspaceLabel);
    expect(screen.queryByText("workspace/d0918d973e2e241d")).not.toBeInTheDocument();

    const workspaceBadge = workspaceLabel.closest('[data-size="meta"]') as HTMLElement;
    expect(workspaceBadge).toHaveAttribute("data-variant", "secondary");
    expect(workspaceBadge).toHaveClass("max-w-full", "overflow-hidden");
    await user.hover(workspaceBadge);
    expect(await screen.findByRole("tooltip")).toHaveTextContent("/Users/ada/project");
  });

  it("toggles the sidebar collapse state when Ctrl+B is pressed", async () => {
    const user = userEvent.setup();

    renderWithProviders(<AppShell />, { route: "/board" });

    await screen.findByRole("navigation", { name: "Primary navigation" });
    expect(useSidebarStore.getState().isOpen).toBe(true);

    await user.keyboard("{Control>}b{/Control}");
    expect(useSidebarStore.getState().isOpen).toBe(false);

    await user.keyboard("{Control>}b{/Control}");
    expect(useSidebarStore.getState().isOpen).toBe(true);
  });

  it("ignores the shortcut when shift or alt modifiers are held", async () => {
    const user = userEvent.setup();

    renderWithProviders(<AppShell />, { route: "/board" });

    await screen.findByRole("navigation", { name: "Primary navigation" });
    expect(useSidebarStore.getState().isOpen).toBe(true);

    await user.keyboard("{Control>}{Shift>}b{/Shift}{/Control}");
    expect(useSidebarStore.getState().isOpen).toBe(true);

    await user.keyboard("{Control>}{Alt>}b{/Alt}{/Control}");
    expect(useSidebarStore.getState().isOpen).toBe(true);
  });

  it("collapses the sidebar when clicking main content", async () => {
    const user = userEvent.setup();

    renderWithProviders(<AppShell />, { route: "/board" });

    expect(useSidebarStore.getState().isOpen).toBe(true);
    await user.click(await screen.findByText("Board Page"));
    expect(useSidebarStore.getState().isOpen).toBe(false);
  });

  it("keeps the sidebar open when clicking inside the sidebar", async () => {
    const user = userEvent.setup();

    renderWithProviders(<AppShell />, { route: "/board" });

    const sidebar = await screen.findByRole("complementary", { name: "Application sidebar" });
    expect(useSidebarStore.getState().isOpen).toBe(true);

    await user.click(sidebar);
    expect(useSidebarStore.getState().isOpen).toBe(true);
  });

  it("toggles the sidebar from the head toggle button", async () => {
    const user = userEvent.setup();

    renderWithProviders(<AppShell />, { route: "/board" });

    expect(useSidebarStore.getState().isOpen).toBe(true);
    await user.click(await screen.findByRole("button", { name: "Collapse sidebar" }));
    expect(useSidebarStore.getState().isOpen).toBe(false);

    await user.click(screen.getByRole("button", { name: "Expand sidebar" }));
    expect(useSidebarStore.getState().isOpen).toBe(true);
  });
});
