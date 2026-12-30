import userEvent from "@testing-library/user-event";
import { act, screen, within } from "@testing-library/react";
import { useSettingsDialog } from "../../hooks/useSettingsDialog";
import {
  createProvider,
  fetchAgentCandidates,
  fetchCommandCandidates,
  fetchConfigBootstrap,
  fetchLocalSttStatus,
  fetchProviderModels,
  fetchProviderAuthFlow,
  fetchProviderUsageLimits,
  fetchSkillCandidates,
  installAgent,
  installCommand,
  installSkill,
  logoutProviderAuth,
  refreshProviderAuth,
  setActiveModelProfile,
  setCommitMessages,
  setNewSessions,
  setNextPromptSuggestions,
  setPromptEnhancementProfile,
  setSttProvider,
  startProviderAuthFlow,
  updateMaintenanceConfig,
  updateUserProfile,
} from "../../api";
import { resetNotificationPreferencesForTests } from "../../lib/notificationPreferences";

import { makeConfigBootstrap } from "./SettingsPage.fixtures";
const originalNotification = globalThis.Notification;
const originalAudioContext = window.AudioContext;
const originalMatchMedia = window.matchMedia;

type MatchMediaChangeListener = (event: MediaQueryListEvent) => void;
type MatchMediaEventListener = EventListenerOrEventListenerObject;

export function installNotificationMock(permission: NotificationPermission) {
  class NotificationMock {
    static permission: NotificationPermission = "default";
    static requestPermission = vi.fn().mockResolvedValue(permission);
  }

  Object.defineProperty(globalThis, "Notification", {
    configurable: true,
    writable: true,
    value: NotificationMock,
  });
  return NotificationMock;
}

function restoreNotificationMock() {
  if (originalNotification) {
    Object.defineProperty(globalThis, "Notification", {
      configurable: true,
      writable: true,
      value: originalNotification,
    });
  } else {
    Reflect.deleteProperty(globalThis, "Notification");
  }

  Object.defineProperty(window, "AudioContext", {
    configurable: true,
    writable: true,
    value: originalAudioContext,
  });
}

function restoreMatchMediaMock() {
  if (originalMatchMedia) {
    Object.defineProperty(window, "matchMedia", {
      configurable: true,
      writable: true,
      value: originalMatchMedia,
    });
  } else {
    Reflect.deleteProperty(window, "matchMedia");
  }
}

export function installColorSchemeMatchMedia(matchesDark: boolean) {
  let currentMatchesDark = matchesDark;
  const query = "(prefers-color-scheme: dark)";
  const listeners = new Set<MatchMediaEventListener>();
  const legacyListeners = new Set<MatchMediaChangeListener>();
  const mediaQueryList = {
    get matches() {
      return currentMatchesDark;
    },
    media: query,
    onchange: null as MediaQueryList["onchange"],
    addEventListener: vi.fn(
      (eventName: string, listener: MatchMediaEventListener | null) => {
        if (eventName === "change" && listener) {
          listeners.add(listener);
        }
      },
    ),
    removeEventListener: vi.fn(
      (eventName: string, listener: MatchMediaEventListener | null) => {
        if (eventName === "change" && listener) {
          listeners.delete(listener);
        }
      },
    ),
    addListener: vi.fn((listener: MatchMediaChangeListener) => {
      legacyListeners.add(listener);
    }),
    removeListener: vi.fn((listener: MatchMediaChangeListener) => {
      legacyListeners.delete(listener);
    }),
    dispatchEvent: vi.fn(() => true),
  } as MediaQueryList;

  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    writable: true,
    value: vi.fn(() => mediaQueryList),
  });

  return {
    setMatchesDark(nextMatchesDark: boolean) {
      currentMatchesDark = nextMatchesDark;
      const event = {
        matches: currentMatchesDark,
        media: query,
      } as MediaQueryListEvent;
      for (const listener of listeners) {
        if (typeof listener === "function") {
          listener(event);
        } else {
          listener.handleEvent(event);
        }
      }
      for (const listener of legacyListeners) {
        listener(event);
      }
      mediaQueryList.onchange?.call(mediaQueryList, event);
    },
  };
}

vi.mock("../../api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api")>();
  return {
    ...actual,
    fetchConfigBootstrap: vi.fn(),
    fetchTodoSettings: vi.fn().mockResolvedValue({ enabled: true }),
    changeTodoSettings: vi.fn(),
    fetchKeepAwakeSettings: vi.fn().mockResolvedValue({ enabled: true }),
    changeKeepAwakeSettings: vi.fn(),
    fetchPersonalMemory: vi.fn().mockResolvedValue({ enabled: true, entries: [] }),
    changePersonalMemory: vi.fn(),
    fetchLocalSttStatus: vi.fn(),
    startLocalSttDownload: vi.fn(),
    fetchProviderModels: vi.fn(),
    createProvider: vi.fn(),
    updateProvider: vi.fn(),
    deleteProvider: vi.fn(),
    createModelProfile: vi.fn(),
    updateModelProfile: vi.fn(),
    deleteModelProfile: vi.fn(),
    setActiveModelProfile: vi.fn(),
    setCommitMessages: vi.fn(),
    setNewSessions: vi.fn(),
    setTitleGeneration: vi.fn(),
    fetchTitleModelStatus: vi.fn(),
    downloadTitleModel: vi.fn(),
    setNextPromptSuggestions: vi.fn(),
    setPromptEnhancementProfile: vi.fn(),
    setSttProvider: vi.fn(),
    startProviderAuthFlow: vi.fn(),
    fetchProviderAuthFlow: vi.fn(),
    fetchProviderUsageLimits: vi.fn(),
    fetchAgentCandidates: vi.fn(),
    installAgent: vi.fn(),
    setAgentEnabled: vi.fn(),
    setAllAgentsEnabled: vi.fn(),
    fetchCommandCandidates: vi.fn(),
    installCommand: vi.fn(),
    fetchKits: vi.fn(),
    installKit: vi.fn(),
    fetchSkillCandidates: vi.fn(),
    installSkill: vi.fn(),
    setSkillEnabled: vi.fn(),
    setAllSkillsEnabled: vi.fn(),
    refreshProviderAuth: vi.fn(),
    logoutProviderAuth: vi.fn(),
    updateMaintenanceConfig: vi.fn(),
    updateComputerConfig: vi.fn(),
    fetchComputerStatus: vi.fn(),
    requestComputerPermissions: vi.fn(),
    updateUserProfile: vi.fn(),
  };
});

export type InstallScenario = {
  existing: string[];
  candidates: string[];
  failing?: string;
};

export async function openSettingsTab(
  user: ReturnType<typeof userEvent.setup>,
  tabName: string,
) {
  const extension = ["Commands", "Skills", "Agents", "Kits"].includes(tabName);
  const label = await screen.findByText(extension ? "Extensions" : tabName, {
    selector: "[data-settings-nav-label]",
  });
  const button = label.closest("button");
  expect(button).not.toBeNull();
  await user.click(button!);
  if (extension) await user.click(await screen.findByRole("tab", { name: tabName }));
}

export async function openProviderActionMenu(
  user: ReturnType<typeof userEvent.setup>,
  providerName: string,
) {
  await user.click(
    await screen.findByRole("button", {
      name: `Open actions for ${providerName} provider`,
    }),
  );
}

export async function openSelectListbox(
  user: ReturnType<typeof userEvent.setup>,
  control: HTMLElement,
) {
  await user.click(control);
  return screen.findByRole("listbox");
}

export async function selectRadixOption(
  user: ReturnType<typeof userEvent.setup>,
  control: HTMLElement,
  optionName: string | RegExp,
) {
  const listbox = await openSelectListbox(user, control);
  await user.click(within(listbox).getByRole("option", { name: optionName }));
}

export async function openProviderKindMenu(user: ReturnType<typeof userEvent.setup>) {
  return openSelectListbox(user, screen.getByRole("combobox", { name: "Kind" }));
}

export async function selectProviderKind(
  user: ReturnType<typeof userEvent.setup>,
  label: string,
) {
  const listbox = await openProviderKindMenu(user);
  await user.click(within(listbox).getByRole("option", { name: label }));
}

function mockProviderAuth() {
  vi.mocked(startProviderAuthFlow).mockResolvedValue({
    provider: makeConfigBootstrap().providers[1],
    auth_status: makeConfigBootstrap().providers[1].auth_status,
    flow: {
      flow_id: "flow-1",
      provider_id: "chatgpt-main",
      backend: "openai-chatgpt",
      method: "browser",
      status: "pending",
      authorization_url: "https://chatgpt.com/auth",
      callback_url: "http://localhost/callback",
      verification_url: null,
      user_code: null,
      interval_seconds: 1,
      error_message: null,
      created_at: "2026-04-16T00:00:00Z",
      updated_at: "2026-04-16T00:00:00Z",
    },
    session: null,
  });
  vi.mocked(fetchProviderAuthFlow).mockResolvedValue({
    provider: {
      ...makeConfigBootstrap().providers[1],
      auth_status: {
        ...makeConfigBootstrap().providers[1].auth_status,
        session_status: "connected",
        has_session: true,
        email: "user@example.com",
        plan_type: "Plus",
        expires_at: 1_800_000_000,
      },
    },
    auth_status: {
      ...makeConfigBootstrap().providers[1].auth_status,
      session_status: "connected",
      has_session: true,
      email: "user@example.com",
      plan_type: "Plus",
      expires_at: 1_800_000_000,
    },
    flow: {
      flow_id: "flow-1",
      provider_id: "chatgpt-main",
      backend: "openai-chatgpt",
      method: "browser",
      status: "completed",
      authorization_url: "https://chatgpt.com/auth",
      callback_url: "http://localhost/callback",
      verification_url: null,
      user_code: null,
      interval_seconds: 1,
      error_message: null,
      created_at: "2026-04-16T00:00:00Z",
      updated_at: "2026-04-16T00:00:02Z",
    },
    session: {
      provider_id: "chatgpt-main",
      backend: "openai-chatgpt",
      expires_at: 1_800_000_000,
      account_id: "acct-1",
      email: "user@example.com",
      plan_type: "Plus",
    },
  });
  vi.mocked(refreshProviderAuth).mockResolvedValue({
    provider: makeConfigBootstrap().providers[1],
    auth_status: {
      ...makeConfigBootstrap().providers[1].auth_status,
      session_status: "connected",
      has_session: true,
      can_refresh: true,
    },
    session: {
      provider_id: "chatgpt-main",
      backend: "openai-chatgpt",
      expires_at: 1_800_000_000,
      account_id: "acct-1",
      email: "user@example.com",
      plan_type: "Plus",
    },
  });
  vi.mocked(logoutProviderAuth).mockResolvedValue({
    provider: makeConfigBootstrap().providers[1],
    auth_status: makeConfigBootstrap().providers[1].auth_status,
    removed: true,
  });
  vi.mocked(fetchProviderUsageLimits).mockResolvedValue({
    provider_id: "chatgpt-main",
    provider_kind: "chatgpt",
    account_label: "user@example.com",
    plan_type: "Plus",
    fetched_at: "2026-05-01T00:00:00Z",
    buckets: [],
  });
}

function mockExtensionCatalogs() {
  vi.mocked(fetchCommandCandidates).mockResolvedValue({
    source: "https://github.com/pbi-agent/commands",
    ref: null,
    candidates: [
      {
        name: "Repo Review",
        command_id: "repo-review",
        slash_alias: "/repo-review",
        description: "Review repository changes",
        model_profile_id: null,
        subpath: null,
        installed: false,
      },
    ],
  });
  vi.mocked(installCommand).mockResolvedValue({
    installed: {
      command_id: "repo-review",
      slash_alias: "/repo-review",
      install_path: ".agents/commands/repo-review.md",
      source: "https://github.com/pbi-agent/commands",
      ref: null,
      subpath: null,
    },
    commands: [
      {
        id: "repo-review",
        name: "Repo Review",
        slash_alias: "/repo-review",
        description: "Review repository changes",
        instructions: "# Repo Review\n\nReview repository changes.",
        path: ".agents/commands/repo-review.md",
        model_profile_id: null,
        allowed_tools: null,
        skills: null,
        sub_agents: null,
      },
    ],
    config_revision: "rev-2",
  });
  vi.mocked(fetchSkillCandidates).mockResolvedValue({
    source: "https://github.com/pbi-agent/skills",
    ref: null,
    candidates: [
      {
        name: "repo-review",
        description: "Review repository changes",
        subpath: null,
        installed: false,
      },
    ],
  });
  vi.mocked(installSkill).mockResolvedValue({
    installed: {
      name: "repo-review",
      install_path: ".agents/skills/repo-review",
      source: "https://github.com/pbi-agent/skills",
      ref: null,
      subpath: null,
    },
    skills: [
      {
        id: "repo-review",
        name: "repo-review",
        description: "Review repository changes",
        instructions: "# repo-review\n\nReview repository changes.",
        path: ".agents/skills/repo-review/SKILL.md",
        enabled: true,
      },
    ],
    config_revision: "rev-2",
  });
  vi.mocked(fetchAgentCandidates).mockResolvedValue({
    source: "https://github.com/pbi-agent/agents",
    ref: null,
    candidates: [
      {
        agent_name: "repo-reviewer",
        description: "Review repository changes",
        model_profile_id: null,
        subpath: null,
        installed: false,
      },
    ],
  });
  vi.mocked(installAgent).mockResolvedValue({
    installed: {
      agent_name: "repo-reviewer",
      install_path: ".agents/agents/repo-reviewer.md",
      source: "https://github.com/pbi-agent/agents",
      ref: null,
      subpath: null,
    },
    agents: [
      {
        id: "repo-reviewer",
        name: "repo-reviewer",
        description: "Review repository changes",
        instructions: "Review repository changes.",
        path: ".agents/agents/repo-reviewer.md",
        model_profile_id: null,
        allowed_tools: null,
        skills: null,
        commands: null,
        sub_agents: null,
        enabled: true,
      },
    ],
    config_revision: "rev-2",
  });
}

export function setupSettingsPage() {
  beforeEach(() => {
    resetNotificationPreferencesForTests();
    window.localStorage.removeItem("pbi-agent-theme");
    document.documentElement.removeAttribute("data-theme");
    document.documentElement.classList.remove("dark");
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(makeConfigBootstrap());
    vi.mocked(fetchLocalSttStatus).mockResolvedValue({
      state: "unsupported",
      downloaded_bytes: 0,
      total_bytes: 0,
      error: null,
    });
    vi.mocked(createProvider).mockResolvedValue({
      provider: {
        id: "chatgpt-new",
        name: "ChatGPT New",
        kind: "chatgpt",
        auth_mode: "chatgpt_account",
        responses_url: null,
        generic_api_url: null,
        google_cloud_project: null,
        google_cloud_location: null,
        secret_source: "none",
        secret_env_var: null,
        has_secret: false,
        supports_stt: false,
        auth_status: {
          auth_mode: "chatgpt_account",
          backend: "openai-chatgpt",
          session_status: "missing",
          has_session: false,
          can_refresh: false,
          account_id: null,
          email: null,
          plan_type: null,
          expires_at: null,
        },
      },
      config_revision: "rev-2",
    });
    vi.mocked(setActiveModelProfile).mockResolvedValue({
      active_profile_id: "qa",
      config_revision: "rev-2",
    });
    vi.mocked(setSttProvider).mockResolvedValue({
      stt_provider_id: "deepgram-main",
      config_revision: "rev-2",
    });
    vi.mocked(setNextPromptSuggestions).mockResolvedValue({ suggest_next_prompt: false, next_prompt_profile_id: null, config_revision: "rev-2" });
    vi.mocked(setNewSessions).mockResolvedValue({ new_sessions_in_worktree: true, config_revision: "rev-2" });
    vi.mocked(setCommitMessages).mockResolvedValue({
      write_commit_messages: true,
      commit_message_profile_id: null,
      config_revision: "rev-2",
    });
    vi.mocked(setPromptEnhancementProfile).mockResolvedValue({
      prompt_enhancement_profile_id: "analysis",
      config_revision: "rev-2",
    });
    mockProviderAuth();
    mockExtensionCatalogs();
    vi.mocked(updateMaintenanceConfig).mockResolvedValue({
      maintenance: { retention_days: 14 },
      config_revision: "rev-2",
    });
    vi.mocked(updateUserProfile).mockResolvedValue({
      user_profile: {
        preferred_name: "Ada",
        role: "Staff engineer",
        about: "Builds developer tools.",
        preferences: "Prefer concise answers.",
        instructions: "Always report validation.",
      },
      config_revision: "rev-2",
    });
    vi.mocked(fetchProviderModels).mockResolvedValue({
      provider_id: "openai-main",
      provider_kind: "openai",
      discovery_supported: true,
      manual_entry_required: false,
      models: [
        {
          id: "gpt-5.4",
          display_name: "GPT-5.4",
          created: 1_713_000_000,
          owned_by: "openai",
          input_modalities: ["text"],
          output_modalities: ["text"],
          aliases: [],
          supports_reasoning_effort: true,
          supported_reasoning_efforts: ["low", "medium", "high", "xhigh"],
          supported_reasoning_modes: [],
        },
        {
          id: "gpt-5.4-mini",
          display_name: "GPT-5.4 mini",
          created: 1_713_000_100,
          owned_by: "openai",
          input_modalities: ["text"],
          output_modalities: ["text"],
          aliases: ["gpt-5-mini"],
          supports_reasoning_effort: true,
          supported_reasoning_efforts: [
            "none",
            "minimal",
            "low",
            "medium",
            "high",
          ],
          supported_reasoning_modes: [],
        },
        {
          id: "gpt-5.6-sol",
          display_name: "GPT-5.6 Sol",
          created: 1_713_000_200,
          owned_by: "openai",
          input_modalities: ["text"],
          output_modalities: ["text"],
          aliases: ["gpt-5.6"],
          supports_reasoning_effort: true,
          supported_reasoning_efforts: [
            "none",
            "low",
            "medium",
            "high",
            "xhigh",
            "max",
          ],
          supported_reasoning_modes: ["standard", "pro"],
        },
      ],
      error: null,
    });
    vi.spyOn(window, "open").mockImplementation(() => null);
  });

  afterEach(() => {
    act(() => {
      useSettingsDialog.setState(useSettingsDialog.getInitialState());
    });
    restoreNotificationMock();
    restoreMatchMediaMock();
    window.localStorage.removeItem("pbi-agent-theme");
    window.localStorage.removeItem("pbi-agent.interactive-mode");
    window.localStorage.removeItem("pbi-agent.paste-snippet-limit");
    document.documentElement.removeAttribute("data-theme");
    document.documentElement.classList.remove("dark");
    vi.clearAllMocks();
    vi.restoreAllMocks();
  });
}
