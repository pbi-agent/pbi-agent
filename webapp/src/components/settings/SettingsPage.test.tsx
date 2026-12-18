import userEvent from "@testing-library/user-event";
import { act, screen, waitFor, within } from "@testing-library/react";
import { SettingsPage } from "./SettingsPage";
import { ThemeProvider } from "../ThemeProvider";
import { renderWithProviders } from "../../test/render";
import { useSettingsDialog } from "../../hooks/useSettingsDialog";
import {
  ApiError,
  createProvider,
  createModelProfile,
  fetchAgentCandidates,
  fetchCommandCandidates,
  fetchConfigBootstrap,
  fetchLocalSttStatus,
  fetchProviderModels,
  fetchProviderAuthFlow,
  fetchProviderUsageLimits,
  fetchKits,
  installKit,
  fetchSkillCandidates,
  installAgent,
  installCommand,
  installSkill,
  logoutProviderAuth,
  refreshProviderAuth,
  setAllAgentsEnabled,
  setAllSkillsEnabled,
  setActiveModelProfile,
  setAgentEnabled,
  setPromptEnhancementProfile,
  setSkillEnabled,
  setSttProvider,
  startLocalSttDownload,
  startProviderAuthFlow,
  updateMaintenanceConfig,
  updateModelProfile,
  updateUserProfile,
} from "../../api";
import type { ConfigBootstrapPayload } from "../../types";
import {
  readNotificationPreferences,
  resetNotificationPreferencesForTests,
  setNotificationPreferences,
} from "../../lib/notificationPreferences";

const originalNotification = globalThis.Notification;
const originalAudioContext = window.AudioContext;
const originalMatchMedia = window.matchMedia;

type MatchMediaChangeListener = (event: MediaQueryListEvent) => void;
type MatchMediaEventListener = EventListenerOrEventListenerObject;

function installNotificationMock(permission: NotificationPermission) {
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

function installColorSchemeMatchMedia(matchesDark: boolean) {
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
    updateUserProfile: vi.fn(),
  };
});

function makeConfigBootstrap(
  overrides: Partial<ConfigBootstrapPayload> = {},
): ConfigBootstrapPayload {
  return {
    config_revision: "rev-1",
    active_profile_id: "analysis",
    stt_provider_id: null,
    prompt_enhancement_profile_id: null,
    maintenance: { retention_days: 30 },
    user_profile: {
      preferred_name: "",
      role: "",
      about: "",
      preferences: "",
      instructions: "",
    },
    providers: [
      {
        id: "openai-main",
        name: "OpenAI Main",
        kind: "openai",
        auth_mode: "api_key",
        responses_url: null,
        generic_api_url: null,
        google_cloud_project: null,
        google_cloud_location: null,
        secret_source: "env_var",
        secret_env_var: "OPENAI_API_KEY",
        has_secret: true,
        supports_stt: true,
        auth_status: {
          auth_mode: "api_key",
          backend: null,
          session_status: "missing",
          has_session: false,
          can_refresh: false,
          account_id: null,
          email: null,
          plan_type: null,
          expires_at: null,
        },
      },
      {
        id: "chatgpt-main",
        name: "ChatGPT Main",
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
    ],
    model_profiles: [
      {
        id: "analysis",
        name: "Analysis",
        provider_id: "openai-main",
        provider: { id: "openai-main", name: "OpenAI Main", kind: "openai" },
        model: "gpt-5.4",
        sub_agent_model: null,
        reasoning_effort: "high",
        reasoning_mode: null,
        max_tokens: null,
        service_tier: null,
        allowed_tools: null,
        max_tool_workers: null,
        max_retries: null,
        compact_threshold: null,
        compact_tail_turns: 2,
        compact_preserve_recent_tokens: 8000,
        compact_tool_output_max_chars: 2000,
        is_active_default: true,
        resolved_runtime: {
          provider: "OpenAI",
          provider_id: "openai-main",
          profile_id: "analysis",
          model: "gpt-5.4",
          sub_agent_model: null,
          reasoning_effort: "high",
          max_tokens: 0,
          service_tier: null,
          allowed_tools: null,
          max_tool_workers: 1,
          max_retries: 1,
          compact_threshold: 1,
          compact_tail_turns: 2,
          compact_preserve_recent_tokens: 8000,
          compact_tool_output_max_chars: 2000,
          responses_url: "https://api.openai.com/v1/responses",
          generic_api_url: "https://api.openai.com/v1/chat/completions",
          supports_image_inputs: true,
        },
      },
      {
        id: "qa",
        name: "QA",
        provider_id: "openai-main",
        provider: { id: "openai-main", name: "OpenAI Main", kind: "openai" },
        model: "gpt-5.4-mini",
        sub_agent_model: null,
        reasoning_effort: "medium",
        reasoning_mode: null,
        max_tokens: null,
        service_tier: null,
        allowed_tools: null,
        max_tool_workers: null,
        max_retries: null,
        compact_threshold: null,
        compact_tail_turns: 2,
        compact_preserve_recent_tokens: 8000,
        compact_tool_output_max_chars: 2000,
        is_active_default: false,
        resolved_runtime: {
          provider: "OpenAI",
          provider_id: "openai-main",
          profile_id: "qa",
          model: "gpt-5.4-mini",
          sub_agent_model: null,
          reasoning_effort: "medium",
          max_tokens: 0,
          service_tier: null,
          allowed_tools: null,
          max_tool_workers: 1,
          max_retries: 1,
          compact_threshold: 1,
          compact_tail_turns: 2,
          compact_preserve_recent_tokens: 8000,
          compact_tool_output_max_chars: 2000,
          responses_url: "https://api.openai.com/v1/responses",
          generic_api_url: "https://api.openai.com/v1/chat/completions",
          supports_image_inputs: true,
        },
      },
    ],
    commands: [],
    skills: [],
    agents: [],
    options: {
      provider_kinds: [
        "openai",
        "chatgpt",
        "github_copilot",
        "google",
        "deepgram",
        "elevenlabs",
      ],
      reasoning_efforts: ["low", "medium", "high", "xhigh"],
      openai_reasoning_modes: ["standard", "pro"],
      openai_service_tiers: [],
      provider_metadata: {
        openai: {
          label: "OpenAI API",
          description: "Uses an OpenAI API key.",
          default_auth_mode: "api_key",
          auth_modes: ["api_key"],
          auth_mode_metadata: {
            api_key: {
              label: "API key",
              account_label: null,
              supported_methods: [],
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
          supports_stt: true,
        },
        azure: {
          label: "Azure",
          description:
            "Uses an Azure API key and resource-specific Responses URL. Model names are Azure deployment names.",
          default_auth_mode: "api_key",
          auth_modes: ["api_key"],
          auth_mode_metadata: {
            api_key: {
              label: "API key",
              account_label: null,
              supported_methods: [],
            },
          },
          default_model: "gpt-4.1",
          default_sub_agent_model: "gpt-4.1-mini",
          default_responses_url: "",
          default_generic_api_url: null,
          supports_responses_url: true,
          supports_generic_api_url: false,
          supports_service_tier: false,
          supports_image_inputs: true,
          supports_model_profiles: true,
          supports_stt: false,
        },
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
        github_copilot: {
          label: "GitHub Copilot Subscription",
          description: "Uses your GitHub Copilot subscription account.",
          default_auth_mode: "copilot_account",
          auth_modes: ["copilot_account"],
          auth_mode_metadata: {
            copilot_account: {
              label: "GitHub Copilot account",
              account_label: "GitHub Copilot subscription account",
              supported_methods: ["device"],
            },
          },
          default_model: "gpt-5.4",
          default_sub_agent_model: "gpt-5-mini",
          default_responses_url: "https://api.githubcopilot.com/responses",
          default_generic_api_url: null,
          supports_responses_url: true,
          supports_generic_api_url: false,
          supports_service_tier: false,
          supports_image_inputs: true,
          supports_model_profiles: true,
          supports_stt: false,
        },
        google: {
          label: "Google",
          description: null,
          default_auth_mode: "api_key",
          auth_modes: ["api_key"],
          auth_mode_metadata: {
            api_key: {
              label: "API key",
              account_label: null,
              supported_methods: [],
            },
          },
          default_model: "gemini-3.1-pro-preview",
          default_sub_agent_model: "gemini-3-flash-preview",
          default_responses_url:
            "https://generativelanguage.googleapis.com/v1beta/interactions",
          default_generic_api_url: null,
          supports_responses_url: true,
          supports_generic_api_url: false,
          supports_service_tier: false,
          supports_image_inputs: true,
          supports_model_profiles: true,
          supports_stt: true,
        },
        deepgram: {
          label: "Deepgram",
          description: "Uses a Deepgram API key for speech-to-text.",
          default_auth_mode: "api_key",
          auth_modes: ["api_key"],
          auth_mode_metadata: {
            api_key: {
              label: "API key",
              account_label: null,
              supported_methods: [],
            },
          },
          default_model: "",
          default_sub_agent_model: null,
          default_responses_url: null,
          default_generic_api_url: null,
          supports_responses_url: false,
          supports_generic_api_url: false,
          supports_service_tier: false,
          supports_image_inputs: false,
          supports_model_profiles: false,
          supports_stt: true,
        },
        elevenlabs: {
          label: "ElevenLabs",
          description: "Uses an ElevenLabs API key for speech-to-text.",
          default_auth_mode: "api_key",
          auth_modes: ["api_key"],
          auth_mode_metadata: {
            api_key: {
              label: "API key",
              account_label: null,
              supported_methods: [],
            },
          },
          default_model: "",
          default_sub_agent_model: null,
          default_responses_url: null,
          default_generic_api_url: null,
          supports_responses_url: false,
          supports_generic_api_url: false,
          supports_service_tier: false,
          supports_image_inputs: false,
          supports_model_profiles: false,
          supports_stt: true,
        },
      },
    },
    ...overrides,
  };
}

function makeApiKeyProvider(
  id: string,
  name: string,
  kind: string,
  hasSecret = true,
): ConfigBootstrapPayload["providers"][number] {
  const envNames: Record<string, string> = {
    openai: "OPENAI_API_KEY",
    google: "GEMINI_API_KEY",
    deepgram: "DEEPGRAM_API_KEY",
    elevenlabs: "ELEVENLABS_API_KEY",
  };
  return {
    id,
    name,
    kind,
    auth_mode: "api_key",
    responses_url: null,
    generic_api_url: null,
    google_cloud_project: null,
    google_cloud_location: null,
    secret_source: "env_var",
    secret_env_var: envNames[kind] ?? `${kind.toUpperCase()}_API_KEY`,
    has_secret: hasSecret,
    supports_stt: ["openai", "xai", "google", "deepgram", "elevenlabs"].includes(kind),
    auth_status: {
      auth_mode: "api_key",
      backend: null,
      session_status: "missing",
      has_session: false,
      can_refresh: false,
      account_id: null,
      email: null,
      plan_type: null,
      expires_at: null,
    },
  };
}

function makeXaiAccountProvider(
  id = "xai-account",
  name = "X Account",
): ConfigBootstrapPayload["providers"][number] {
  return {
    id,
    name,
    kind: "xai",
    auth_mode: "xai_account",
    responses_url: null,
    generic_api_url: null,
    google_cloud_project: null,
    google_cloud_location: null,
    secret_source: "none",
    secret_env_var: null,
    has_secret: false,
    supports_stt: false,
    auth_status: {
      auth_mode: "xai_account",
      backend: "xai-account",
      session_status: "connected",
      has_session: true,
      can_refresh: true,
      account_id: "x-account-1",
      email: "x@example.com",
      plan_type: "SuperGrok",
      expires_at: 1_800_000_000,
    },
  };
}

function withXaiMetadata(
  bootstrap: ConfigBootstrapPayload,
  supportsStt = true,
): ConfigBootstrapPayload {
  return {
    ...bootstrap,
    options: {
      ...bootstrap.options,
      provider_kinds: [...bootstrap.options.provider_kinds, "xai"],
      provider_metadata: {
        ...bootstrap.options.provider_metadata,
        xai: {
          label: "xAI",
          description: "Uses xAI API keys or X account subscription auth.",
          default_auth_mode: "api_key",
          auth_modes: ["api_key", "xai_account"],
          auth_mode_metadata: {
            api_key: {
              label: "API key",
              account_label: null,
              supported_methods: [],
            },
            xai_account: {
              label: "X account",
              account_label: "X / SuperGrok subscription account",
              supported_methods: ["browser"],
            },
          },
          default_model: "grok-4.20",
          default_sub_agent_model: "grok-4.1-fast",
          default_responses_url: "https://api.x.ai/v1/responses",
          default_generic_api_url: null,
          supports_responses_url: true,
          supports_generic_api_url: false,
          supports_service_tier: false,
          supports_image_inputs: true,
          supports_model_profiles: true,
          supports_stt: supportsStt,
        },
      },
    },
  };
}

type InstallScenario = {
  existing: string[];
  candidates: string[];
  failing?: string;
};

async function openSettingsTab(
  user: ReturnType<typeof userEvent.setup>,
  tabName: string,
) {
  const label = await screen.findByText(tabName, {
    selector: "[data-settings-nav-label]",
  });
  const button = label.closest("button");
  expect(button).not.toBeNull();
  await user.click(button!);
}

async function openProviderActionMenu(
  user: ReturnType<typeof userEvent.setup>,
  providerName: string,
) {
  await user.click(
    await screen.findByRole("button", {
      name: `Open actions for ${providerName} provider`,
    }),
  );
}

async function openSelectListbox(
  user: ReturnType<typeof userEvent.setup>,
  control: HTMLElement,
) {
  await user.click(control);
  return screen.findByRole("listbox");
}

async function selectRadixOption(
  user: ReturnType<typeof userEvent.setup>,
  control: HTMLElement,
  optionName: string | RegExp,
) {
  const listbox = await openSelectListbox(user, control);
  await user.click(within(listbox).getByRole("option", { name: optionName }));
}

async function openProviderKindMenu(user: ReturnType<typeof userEvent.setup>) {
  return openSelectListbox(user, screen.getByRole("combobox", { name: "Kind" }));
}

async function selectProviderKind(
  user: ReturnType<typeof userEvent.setup>,
  label: string,
) {
  const listbox = await openProviderKindMenu(user);
  await user.click(within(listbox).getByRole("option", { name: label }));
}

describe("SettingsPage", () => {
  beforeEach(() => {
    act(() => {
      useSettingsDialog.getState().openSettings();
    });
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
    vi.mocked(setPromptEnhancementProfile).mockResolvedValue({
      prompt_enhancement_profile_id: "analysis",
      config_revision: "rev-2",
    });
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
      useSettingsDialog.getState().closeSettings();
    });
    restoreNotificationMock();
    restoreMatchMediaMock();
    window.localStorage.removeItem("pbi-agent-theme");
    window.localStorage.removeItem("pbi-agent.paste-snippet-limit");
    document.documentElement.removeAttribute("data-theme");
    document.documentElement.classList.remove("dark");
    vi.clearAllMocks();
    vi.restoreAllMocks();
  });

  it("renders notification controls with desktop and sound disabled by default", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Notifications");

    const desktopCheckbox = await screen.findByRole("checkbox", {
      name: /desktop notifications/i,
    });
    const soundCheckbox = screen.getByRole("checkbox", {
      name: /sound notifications/i,
    });

    expect(desktopCheckbox).not.toBeChecked();
    expect(soundCheckbox).not.toBeChecked();
    expect(screen.getByText(/session\s+finishes/i)).toBeInTheDocument();
  });

  it("renders theme choices in the appearance tab", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Appearance");

    expect(screen.getByRole("radio", { name: "System theme" })).toHaveAttribute(
      "data-theme-option",
      "system",
    );
    expect(screen.getByRole("radio", { name: "Prism theme" })).toHaveAttribute(
      "data-theme-option",
      "prism",
    );
    expect(screen.getByRole("radio", { name: "Light theme" })).toHaveAttribute(
      "data-theme-option",
      "light",
    );
    expect(screen.getByRole("radio", { name: "Dark theme" })).toHaveAttribute(
      "data-theme-option",
      "dark",
    );
  });

  it("edits the browser-stored paste snippet limit in the appearance tab", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Appearance");

    const limitInput = screen.getByRole("spinbutton", { name: "Paste snippet limit" });
    expect(limitInput).toHaveValue(100);
    expect(window.localStorage.getItem("pbi-agent.paste-snippet-limit")).toBeNull();

    await user.clear(limitInput);
    await user.type(limitInput, "250");

    expect(limitInput).toHaveValue(250);
    expect(window.localStorage.getItem("pbi-agent.paste-snippet-limit")).toBe("250");
  });

  it.each([
    ["dark", true],
    ["light", false],
  ] as const)(
    "defaults to System and applies the system %s preference",
    async (resolvedTheme, matchesDark) => {
      const user = userEvent.setup();
      installColorSchemeMatchMedia(matchesDark);

      renderWithProviders(
        <ThemeProvider>
          <SettingsPage />
        </ThemeProvider>,
      );

      await waitFor(() =>
        expect(document.documentElement.dataset.theme).toBe(resolvedTheme),
      );

      await openSettingsTab(user, "Appearance");
      const systemThemeOption = screen.getByRole("radio", {
        name: "System theme",
      });
      expect(systemThemeOption).toHaveAttribute("data-state", "on");
      expect(systemThemeOption).toHaveAttribute("aria-checked", "true");
    },
  );

  it("updates the active theme when the system preference changes", async () => {
    const user = userEvent.setup();
    const colorScheme = installColorSchemeMatchMedia(false);

    renderWithProviders(
      <ThemeProvider>
        <SettingsPage />
      </ThemeProvider>,
    );

    await openSettingsTab(user, "Appearance");
    expect(screen.getByRole("radio", { name: "System theme" })).toHaveAttribute(
      "aria-checked",
      "true",
    );

    await waitFor(() => expect(document.documentElement.dataset.theme).toBe("light"));

    act(() => colorScheme.setMatchesDark(true));
    await waitFor(() => expect(document.documentElement.dataset.theme).toBe("dark"));
    expect(document.documentElement).toHaveClass("dark");

    act(() => colorScheme.setMatchesDark(false));
    await waitFor(() => expect(document.documentElement.dataset.theme).toBe("light"));
    expect(document.documentElement).not.toHaveClass("dark");
  });

  it("keeps an existing saved theme instead of defaulting to System", async () => {
    const user = userEvent.setup();
    const colorScheme = installColorSchemeMatchMedia(false);
    window.localStorage.setItem("pbi-agent-theme", "prism");

    renderWithProviders(
      <ThemeProvider>
        <SettingsPage />
      </ThemeProvider>,
    );

    await waitFor(() => expect(document.documentElement.dataset.theme).toBe("prism"));

    await openSettingsTab(user, "Appearance");
    const prismThemeOption = screen.getByRole("radio", { name: "Prism theme" });
    expect(prismThemeOption).toHaveAttribute("data-state", "on");
    expect(prismThemeOption).toHaveAttribute("aria-checked", "true");

    act(() => colorScheme.setMatchesDark(true));
    expect(document.documentElement.dataset.theme).toBe("prism");
  });

  it.each([
    ["Prism theme", "prism", false, true],
    ["Light theme", "light", false, true],
    ["Dark theme", "dark", true, false],
  ] as const)(
    "persists %s and stops following system changes",
    async (optionName, selectedTheme, initialMatchesDark, nextMatchesDark) => {
      const user = userEvent.setup();
      const colorScheme = installColorSchemeMatchMedia(initialMatchesDark);

      renderWithProviders(
        <ThemeProvider>
          <SettingsPage />
        </ThemeProvider>,
      );

      await openSettingsTab(user, "Appearance");
      const themeOption = screen.getByRole("radio", { name: optionName });

      await user.click(themeOption);

      await waitFor(() =>
        expect(document.documentElement.dataset.theme).toBe(selectedTheme),
      );
      expect(window.localStorage.getItem("pbi-agent-theme")).toBe(selectedTheme);
      expect(themeOption).toHaveAttribute("data-state", "on");
      expect(themeOption).toHaveAttribute("aria-checked", "true");

      act(() => colorScheme.setMatchesDark(nextMatchesDark));
      expect(document.documentElement.dataset.theme).toBe(selectedTheme);
    },
  );

  it("requests browser permission from the desktop notification control", async () => {
    const user = userEvent.setup();
    const notificationMock = installNotificationMock("granted");

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Notifications");

    await user.click(await screen.findByRole("checkbox", {
      name: /desktop notifications/i,
    }));

    await waitFor(() =>
      expect(notificationMock.requestPermission).toHaveBeenCalledTimes(1),
    );
    expect(readNotificationPreferences().desktopEnabled).toBe(true);
  });

  it("keeps desktop notifications disabled when browser permission is denied", async () => {
    const user = userEvent.setup();
    installNotificationMock("denied");

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Notifications");

    await user.click(await screen.findByRole("checkbox", {
      name: /desktop notifications/i,
    }));

    await waitFor(() =>
      expect(readNotificationPreferences().desktopEnabled).toBe(false),
    );
  });

  it("persists the sound notification setting and reveals the sound picker", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Notifications");

    expect(
      screen.queryByRole("combobox", { name: /notification sound/i }),
    ).not.toBeInTheDocument();

    await user.click(await screen.findByRole("checkbox", {
      name: /sound notifications/i,
    }));

    expect(readNotificationPreferences().soundEnabled).toBe(true);
    expect(
      screen.getByRole("combobox", { name: /notification sound/i }),
    ).toBeInTheDocument();
  });

  it("persists the selected notification sound", async () => {
    const user = userEvent.setup();
    setNotificationPreferences({ soundEnabled: true });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Notifications");

    await selectRadixOption(
      user,
      await screen.findByRole("combobox", { name: /notification sound/i }),
      "Pulse",
    );

    expect(readNotificationPreferences().soundId).toBe("pulse");
    expect(screen.getByText(/two quick alert pulses/i)).toBeInTheDocument();
  });

  it("hides notification sound selection and preview when sounds are disabled", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Notifications");

    await screen.findByRole("checkbox", { name: /sound notifications/i });

    expect(
      screen.queryByRole("combobox", { name: /notification sound/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /preview notification sound/i }),
    ).not.toBeInTheDocument();
  });

  it("previews the selected notification sound when sounds are enabled", async () => {
    const user = userEvent.setup();
    const start = vi.fn();
    const stop = vi.fn();
    const connect = vi.fn();
    const setValueAtTime = vi.fn();
    const exponentialRampToValueAtTime = vi.fn();
    setNotificationPreferences({ soundEnabled: true, soundId: "pop" });

    class AudioContextMock {
      state = "running" as AudioContextState;
      currentTime = 1;
      destination = {} as AudioDestinationNode;
      close = vi.fn();
      resume = vi.fn();

      createOscillator() {
        return {
          type: "sine" as OscillatorType,
          frequency: { setValueAtTime, exponentialRampToValueAtTime },
          connect,
          start,
          stop,
          addEventListener: vi.fn((_event: string, callback: () => void) => callback()),
        };
      }

      createGain() {
        return {
          gain: { setValueAtTime, exponentialRampToValueAtTime },
          connect,
        };
      }
    }

    Object.defineProperty(window, "AudioContext", {
      configurable: true,
      writable: true,
      value: AudioContextMock,
    });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Notifications");

    await user.click(
      await screen.findByRole("button", { name: /preview notification sound/i }),
    );

    expect(start).toHaveBeenCalled();
    expect(stop).toHaveBeenCalledTimes(start.mock.calls.length);
  });

  it("shows command cards with skill-style metadata and previews markdown", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        commands: [
          {
            id: "review",
            name: "Review",
            slash_alias: "/review",
            description: "Review Mode",
            path: ".agents/commands/review.md",
            model_profile_id: "analysis",
            allowed_tools: ["read_media", "shell"],
            skills: ["fastapi", "shadcn"],
            sub_agents: ["confidence-checker", "fixer"],
            instructions:
              "# Review Mode\n\nReview proposed code changes.\n\n- Bugs\n- Tests",
          },
        ],
      }),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Commands");

    expect(await screen.findByText("Review")).toBeInTheDocument();
    expect(screen.getByText("Review Mode")).toBeInTheDocument();
    const commandCard = screen.getByText("Review Mode").closest("[data-settings-command-card]");
    expect(commandCard).not.toBeNull();
    expect(
      within(commandCard as HTMLElement).getAllByText(".agents/commands/review.md").length,
    ).toBeGreaterThanOrEqual(1);
    expect(within(commandCard as HTMLElement).queryByText("/review")).not.toBeInTheDocument();
    expect(
      within(commandCard as HTMLElement).queryByText("Tools: read_media, shell"),
    ).not.toBeInTheDocument();
    expect(
      within(commandCard as HTMLElement).queryByText("Skills: fastapi, shadcn"),
    ).not.toBeInTheDocument();
    expect(
      within(commandCard as HTMLElement).queryByText(
        "Sub-agents: confidence-checker, fixer",
      ),
    ).not.toBeInTheDocument();
    expect(
      within(commandCard as HTMLElement).queryByText("Profile: analysis"),
    ).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Preview" }));

    const dialog = await screen.findByRole("dialog", { name: "Review" });
    expect(within(dialog).getByText("/review")).toBeInTheDocument();
    expect(within(dialog).getByText("Profile: analysis")).toBeInTheDocument();
    expect(within(dialog).getByText("Tools: read_media, shell")).toBeInTheDocument();
    expect(within(dialog).getByText("Skills: fastapi, shadcn")).toBeInTheDocument();
    expect(
      within(dialog).getByText("Sub-agents: confidence-checker, fixer"),
    ).toBeInTheDocument();
    expect(within(dialog).getByRole("heading", { name: "Review Mode" })).toBeInTheDocument();
    expect(within(dialog).getByText("Review proposed code changes.")).toBeInTheDocument();
    expect(within(dialog).getByText("Bugs")).toBeInTheDocument();
  });

  it("does not fetch command candidates until the add command dialog opens", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Commands");

    expect(await screen.findByText("Project Commands")).toBeInTheDocument();
    expect(
      screen.getByText("Installed slash commands from .agents/commands"),
    ).toBeInTheDocument();
    expect(screen.queryByText("Add Markdown files under")).not.toBeInTheDocument();
    expect(fetchCommandCandidates).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Add Command" }));

    await waitFor(() => expect(fetchCommandCandidates).toHaveBeenCalledWith(null));
  });

  it("loads default command candidates when opening Add Command", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Commands");
    await user.click(await screen.findByRole("button", { name: "Add Command" }));

    const dialog = await screen.findByRole("dialog", {
      name: "Add Project Command",
    });
    expect(await within(dialog).findByText("/repo-review")).toBeInTheDocument();
    expect(fetchCommandCandidates).toHaveBeenCalledWith(null);
  });

  it("keeps a long command catalog inside a viewport-bounded scroll body", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchCommandCandidates).mockResolvedValue({
      source: "https://github.com/pbi-agent/commands",
      ref: "main",
      candidates: Array.from({ length: 30 }, (_, index) => ({
        name: `Suggested command ${index + 1}`,
        command_id: `suggested-${index + 1}`,
        slash_alias: `/suggested-${index + 1}`,
        description: "A suggested project command",
        model_profile_id: null,
        subpath: null,
        installed: false,
      })),
    });

    renderWithProviders(<SettingsPage />);
    await openSettingsTab(user, "Commands");
    await user.click(await screen.findByRole("button", { name: "Add Command" }));

    const dialog = await screen.findByRole("dialog", {
      name: "Add Project Command",
    });
    const lastCommand = await within(dialog).findByText("/suggested-30");

    // jsdom cannot measure overflow; guard the layout contract that allows
    // the body to shrink and scroll while the dialog header stays visible.
    expect(dialog).toHaveClass(
      "flex",
      "flex-col",
      "max-h-dvh",
      "overflow-hidden",
    );
    const scrollBody = lastCommand.closest(".overflow-y-auto");
    expect(scrollBody).toHaveClass("min-h-0");
    expect(scrollBody?.parentElement).toBe(dialog);
    expect(scrollBody).toContainElement(
      within(dialog).getByRole("textbox", { name: "Custom source" }),
    );
    const header = within(dialog)
      .getByRole("heading", { name: "Add Project Command" })
      .closest('[data-slot="dialog-header"]');
    expect(header).toHaveClass("shrink-0");
    expect(scrollBody).not.toContainElement(header as HTMLElement);
    expect(
      within(dialog).getAllByRole("button", { name: "Install" }),
    ).toHaveLength(30);
  });

  it.each([
    { tab: "Skills", element: "Skill" },
    { tab: "Agents", element: "Agent" },
  ])("keeps a long $tab catalog inside a viewport-bounded scroll body", async ({ tab, element }) => {
    const user = userEvent.setup();
    const candidates = Array.from({ length: 30 }, (_, index) => ({
      name: `suggested-${index + 1}`,
      agent_name: `suggested-${index + 1}`,
      description: "A suggested project element",
      model_profile_id: null,
      subpath: null,
      installed: false,
    }));
    const fetchCandidates = element === "Skill" ? fetchSkillCandidates : fetchAgentCandidates;
    vi.mocked(fetchCandidates).mockResolvedValue({
      source: `https://github.com/pbi-agent/${tab.toLowerCase()}`,
      ref: "main",
      candidates,
    });

    renderWithProviders(<SettingsPage />);
    await openSettingsTab(user, tab);
    await user.click(await screen.findByRole("button", { name: `Add ${element}` }));

    const dialog = await screen.findByRole("dialog", { name: `Add Project ${element}` });
    const lastCandidate = await within(dialog).findByText("suggested-30");
    // jsdom cannot measure overflow; assert the shrink/scroll layout contract.
    expect(dialog).toHaveClass("flex", "flex-col", "max-h-dvh", "overflow-hidden");
    const scrollBody = lastCandidate.closest(".overflow-y-auto");
    expect(scrollBody).toHaveClass("min-h-0");
    expect(scrollBody?.parentElement).toBe(dialog);
    expect(scrollBody).toContainElement(
      within(dialog).getByRole("textbox", { name: "Custom source" }),
    );
    const header = within(dialog)
      .getByRole("heading", { name: `Add Project ${element}` })
      .closest('[data-slot="dialog-header"]');
    expect(header).toHaveClass("shrink-0");
    expect(scrollBody).not.toContainElement(header as HTMLElement);
    expect(within(dialog).getAllByRole("button", { name: "Install" })).toHaveLength(30);
  });

  it("installs a selected command, refetches settings, and keeps the dialog open", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap)
      .mockResolvedValueOnce(makeConfigBootstrap())
      .mockResolvedValue(
        makeConfigBootstrap({
          config_revision: "rev-2",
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
        }),
      );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Commands");
    await user.click(await screen.findByRole("button", { name: "Add Command" }));
    const dialog = await screen.findByRole("dialog", {
      name: "Add Project Command",
    });
    await within(dialog).findByText("/repo-review");
    await user.click(within(dialog).getByRole("button", { name: "Install" }));

    await waitFor(() =>
      expect(installCommand).toHaveBeenCalledWith({
        source: "https://github.com/pbi-agent/commands",
        command_name: "repo-review",
      }),
    );
    await waitFor(() => expect(fetchConfigBootstrap).toHaveBeenCalledTimes(2));
    expect(
      await screen.findByText(".agents/commands/repo-review.md"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("dialog", { name: "Add Project Command" }),
    ).toBeInTheDocument();
    expect(await within(dialog).findByText("Installed")).toBeInTheDocument();
  });

  it("reveals Replace existing on command install conflict and retries with force", async () => {
    const user = userEvent.setup();
    vi.mocked(installCommand)
      .mockRejectedValueOnce(new ApiError("Command already installed", 409))
      .mockResolvedValueOnce({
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

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Commands");
    await user.click(await screen.findByRole("button", { name: "Add Command" }));
    const dialog = await screen.findByRole("dialog", {
      name: "Add Project Command",
    });
    await within(dialog).findByText("/repo-review");
    await user.click(within(dialog).getByRole("button", { name: "Install" }));

    expect(await within(dialog).findByText("Command already installed")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Replace existing" }));

    await waitFor(() =>
      expect(installCommand).toHaveBeenLastCalledWith({
        source: "https://github.com/pbi-agent/commands",
        command_name: "repo-review",
        force: true,
      }),
    );
  });

  it("browses command candidates from a custom source", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchCommandCandidates)
      .mockResolvedValueOnce({
        source: "https://github.com/pbi-agent/commands",
        ref: null,
        candidates: [],
      })
      .mockResolvedValueOnce({
        source: "owner/private-repo",
        ref: "main",
        candidates: [
          {
            name: "Private Review",
            command_id: "private-review",
            slash_alias: "/private-review",
            description: "Private review workflow",
            model_profile_id: "analysis",
            subpath: "commands/private-review.md",
            installed: false,
          },
        ],
      });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Commands");
    await user.click(await screen.findByRole("button", { name: "Add Command" }));
    const dialog = await screen.findByRole("dialog", {
      name: "Add Project Command",
    });
    await waitFor(() => expect(fetchCommandCandidates).toHaveBeenCalledWith(null));

    await user.type(
      within(dialog).getByLabelText("Custom source"),
      "owner/private-repo",
    );
    await user.click(within(dialog).getByRole("button", { name: "Browse" }));

    await waitFor(() =>
      expect(fetchCommandCandidates).toHaveBeenLastCalledWith("owner/private-repo"),
    );
    expect(await within(dialog).findByText("/private-review")).toBeInTheDocument();
    expect(within(dialog).getByText("Profile: analysis")).toBeInTheDocument();
  });

  it("shows settings navigation in the requested grouping order", async () => {
    renderWithProviders(<SettingsPage />);

    expect(
      await screen.findByText("Models", {
        selector: "[data-settings-nav-group-label]",
      }),
    ).toBeInTheDocument();

    const groups = Array.from(document.querySelectorAll("[data-settings-nav-group]"));
    expect(
      groups.map((group) =>
        group.querySelector("[data-settings-nav-group-label]")?.textContent,
      ),
    ).toEqual(["General", "Models", "Project", "Desktop", "Data"]);
    expect(
      groups.map((group) =>
        Array.from(group.querySelectorAll("[data-settings-nav-label]")).map(
          (item) => item.textContent,
        ),
      ),
    ).toEqual([
      ["Profile"],
      ["Providers", "Model Profiles", "Speech-to-text", "Prompt enhancement"],
      ["Commands", "Skills", "Agents", "Kits", "Hooks", "Channels"],
      ["Appearance", "Notifications"],
      ["Maintenance"],
    ]);
  });

  it("opens the Providers settings tab by default", async () => {
    renderWithProviders(<SettingsPage />);

    expect(
      await screen.findByRole("button", { name: "Add Provider" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Model and speech provider connections and credentials"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", {
        name: /Providers\s*Connections and credentials/,
      }),
    ).toHaveAttribute("aria-pressed", "true");
    expect(
      screen.queryByRole("button", { name: "Add Profile" }),
    ).not.toBeInTheDocument();
  });

  it("loads and saves the global user profile", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        user_profile: {
          preferred_name: "Ada",
          role: "Staff engineer",
          about: "Builds developer tools.",
          preferences: "Prefer concise answers.",
          instructions: "Always report validation.",
        },
      }),
    );
    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Profile");

    expect(await screen.findByLabelText("Preferred name")).toHaveValue("Ada");
    expect(screen.getByLabelText("Role or occupation")).toHaveValue(
      "Staff engineer",
    );
    expect(screen.getByLabelText("About you")).toHaveValue(
      "Builds developer tools.",
    );
    const preferences = screen.getByLabelText("Preferences");
    await user.clear(preferences);
    await user.type(preferences, "Lead with the outcome.");
    await openSettingsTab(user, "Providers");
    await openSettingsTab(user, "Profile");
    expect(screen.getByLabelText("Preferences")).toHaveValue(
      "Lead with the outcome.",
    );
    const instructions = screen.getByLabelText("Global instructions");
    await user.clear(instructions);
    await user.type(instructions, "Preserve project conventions.");
    await user.click(screen.getByRole("button", { name: "Save Changes" }));

    await waitFor(() => {
      expect(updateUserProfile).toHaveBeenCalledWith(
        {
          preferred_name: "Ada",
          role: "Staff engineer",
          about: "Builds developer tools.",
          preferences: "Lead with the outcome.",
          instructions: "Preserve project conventions.",
        },
        "rev-1",
      );
    });
  });

  it("preserves global profile edits after a revision conflict", async () => {
    const user = userEvent.setup();
    const initial = makeConfigBootstrap({
      user_profile: {
        preferred_name: "Ada",
        role: "",
        about: "",
        preferences: "",
        instructions: "Keep my draft.",
      },
    });
    const changedOnDisk = makeConfigBootstrap({
      config_revision: "rev-2",
      user_profile: {
        preferred_name: "Grace",
        role: "",
        about: "",
        preferences: "",
        instructions: "Changed elsewhere.",
      },
    });
    vi.mocked(fetchConfigBootstrap)
      .mockResolvedValueOnce(initial)
      .mockResolvedValue(changedOnDisk);
    vi.mocked(updateUserProfile).mockRejectedValueOnce(
      new ApiError("Config has changed on disk.", 409),
    );
    vi.mocked(updateUserProfile).mockResolvedValueOnce({
      user_profile: {
        preferred_name: "Ada",
        role: "",
        about: "",
        preferences: "",
        instructions: "Unsaved local instructions.",
      },
      config_revision: "rev-3",
    });
    const { queryClient } = renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Profile");
    const instructions = await screen.findByLabelText("Global instructions");
    await user.clear(instructions);
    await user.type(instructions, "Unsaved local instructions.");
    act(() => {
      queryClient.setQueryData(["config-bootstrap"], changedOnDisk);
    });
    await user.click(screen.getByRole("button", { name: "Save Changes" }));

    expect(updateUserProfile).toHaveBeenNthCalledWith(
      1,
      expect.objectContaining({
        preferred_name: "Ada",
        instructions: "Unsaved local instructions.",
      }),
      "rev-1",
    );
    expect(
      await screen.findByText(
        "Settings were changed while you were editing. Please review and resubmit.",
      ),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByLabelText("Global instructions")).toHaveValue(
        "Unsaved local instructions.",
      ),
    );
    await user.click(screen.getByRole("button", { name: "Save Changes" }));
    await waitFor(() =>
      expect(updateUserProfile).toHaveBeenNthCalledWith(
        2,
        expect.objectContaining({
          preferred_name: "Ada",
          instructions: "Unsaved local instructions.",
        }),
        "rev-2",
      ),
    );
  });

  it("shows agent cards with preview markdown", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        agents: [
          {
            id: "code-reviewer",
            name: "code-reviewer",
            description: "Review code changes",
            instructions: "# Agent Prompt\n\nReview code changes carefully.",
            path: ".agents/agents/code-reviewer.md",
            model_profile_id: "analysis",
            allowed_tools: ["read_media", "shell"],
            skills: ["fastapi", "shadcn"],
            commands: ["review"],
            sub_agents: ["confidence-checker", "fixer"],
            enabled: true,
          },
        ],
      }),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Agents");

    expect(await screen.findByText("code-reviewer")).toBeInTheDocument();
    expect(screen.getByText("Review code changes")).toBeInTheDocument();
    expect(screen.queryByText("Tools: read_media, shell")).not.toBeInTheDocument();
    expect(screen.queryByText("Skills: fastapi, shadcn")).not.toBeInTheDocument();
    expect(screen.queryByText("Commands: review")).not.toBeInTheDocument();
    expect(
      screen.queryByText("Sub-agents: confidence-checker, fixer"),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("Profile: analysis")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Preview" }));

    const dialog = await screen.findByRole("dialog", { name: "code-reviewer" });
    expect(within(dialog).getByText("Profile: analysis")).toBeInTheDocument();
    expect(within(dialog).getByText("Tools: read_media, shell")).toBeInTheDocument();
    expect(within(dialog).getByText("Skills: fastapi, shadcn")).toBeInTheDocument();
    expect(within(dialog).getByText("Commands: review")).toBeInTheDocument();
    expect(
      within(dialog).getByText("Sub-agents: confidence-checker, fixer"),
    ).toBeInTheDocument();
    expect(within(dialog).getByRole("heading", { name: "Agent Prompt" })).toBeInTheDocument();
    expect(within(dialog).getByText("Review code changes carefully.")).toBeInTheDocument();
  });

  it("toggles project agents individually and in bulk", async () => {
    const user = userEvent.setup();
    const agents = [
      {
        id: "code-reviewer",
        name: "code-reviewer",
        description: "Review code changes",
        instructions: "Review code changes carefully.",
        path: ".agents/agents/code-reviewer.md",
        model_profile_id: null,
        allowed_tools: null,
        skills: null,
        commands: null,
        sub_agents: null,
        enabled: true,
      },
    ];
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({ agents }),
    );
    vi.mocked(setAgentEnabled).mockResolvedValue({
      agents: [{ ...agents[0], enabled: false }],
      config_revision: "rev-2",
    });
    vi.mocked(setAllAgentsEnabled).mockResolvedValue({
      agents: [{ ...agents[0], enabled: true }],
      config_revision: "rev-3",
    });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Agents");
    await user.click(await screen.findByRole("switch", { name: "Disable code-reviewer" }));
    await waitFor(() => expect(setAgentEnabled).toHaveBeenCalledWith("code-reviewer", false));

    await user.click(screen.getByRole("button", { name: "Enable all" }));
    await waitFor(() => expect(setAllAgentsEnabled).toHaveBeenCalledWith(true));
  });

  it("does not fetch agent candidates until the add agent dialog opens", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Agents");

    expect(await screen.findByText("Project Agents")).toBeInTheDocument();
    expect(
      screen.getByText("Installed sub-agents from .agents/agents"),
    ).toBeInTheDocument();
    expect(
      screen.queryByText(/New sessions see installed agents immediately/),
    ).not.toBeInTheDocument();
    expect(fetchAgentCandidates).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Add Agent" }));

    await waitFor(() => expect(fetchAgentCandidates).toHaveBeenCalledWith(null));
  });

  it("loads default agent candidates when opening Add Agent", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Agents");
    await user.click(await screen.findByRole("button", { name: "Add Agent" }));

    const dialog = await screen.findByRole("dialog", { name: "Add Project Agent" });
    expect(await within(dialog).findByText("repo-reviewer")).toBeInTheDocument();
    expect(fetchAgentCandidates).toHaveBeenCalledWith(null);
  });

  it("installs a selected agent, refetches settings, and keeps the dialog open", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap)
      .mockResolvedValueOnce(makeConfigBootstrap())
      .mockResolvedValue(
        makeConfigBootstrap({
          config_revision: "rev-2",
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
        }),
      );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Agents");
    await user.click(await screen.findByRole("button", { name: "Add Agent" }));
    const dialog = await screen.findByRole("dialog", { name: "Add Project Agent" });
    await within(dialog).findByText("repo-reviewer");
    await user.click(within(dialog).getByRole("button", { name: "Install" }));

    await waitFor(() =>
      expect(installAgent).toHaveBeenCalledWith({
        source: "https://github.com/pbi-agent/agents",
        agent_name: "repo-reviewer",
      }),
    );
    await waitFor(() => expect(fetchConfigBootstrap).toHaveBeenCalledTimes(2));
    expect(
      await screen.findByText(".agents/agents/repo-reviewer.md"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("dialog", { name: "Add Project Agent" }),
    ).toBeInTheDocument();
    expect(await within(dialog).findByText("Installed")).toBeInTheDocument();
  });

  it("reveals Replace existing on agent install conflict and retries with force", async () => {
    const user = userEvent.setup();
    vi.mocked(installAgent)
      .mockRejectedValueOnce(new ApiError("Agent already installed", 409))
      .mockResolvedValueOnce({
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

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Agents");
    await user.click(await screen.findByRole("button", { name: "Add Agent" }));
    const dialog = await screen.findByRole("dialog", { name: "Add Project Agent" });
    await within(dialog).findByText("repo-reviewer");
    await user.click(within(dialog).getByRole("button", { name: "Install" }));

    expect(await within(dialog).findByText("Agent already installed")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Replace existing" }));

    await waitFor(() =>
      expect(installAgent).toHaveBeenLastCalledWith({
        source: "https://github.com/pbi-agent/agents",
        agent_name: "repo-reviewer",
        force: true,
      }),
    );
  });

  it("browses agent candidates from a custom source", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchAgentCandidates)
      .mockResolvedValueOnce({
        source: "https://github.com/pbi-agent/agents",
        ref: null,
        candidates: [],
      })
      .mockResolvedValueOnce({
        source: "owner/private-repo",
        ref: "main",
        candidates: [
          {
            agent_name: "private-reviewer",
            description: "Private reviewer",
            model_profile_id: null,
            subpath: "agents/private-reviewer.md",
            installed: false,
          },
        ],
      });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Agents");
    await user.click(await screen.findByRole("button", { name: "Add Agent" }));
    const dialog = await screen.findByRole("dialog", { name: "Add Project Agent" });
    await waitFor(() => expect(fetchAgentCandidates).toHaveBeenCalledWith(null));

    await user.type(
      within(dialog).getByLabelText("Custom source"),
      "owner/private-repo",
    );
    await user.click(within(dialog).getByRole("button", { name: "Browse" }));

    await waitFor(() =>
      expect(fetchAgentCandidates).toHaveBeenLastCalledWith("owner/private-repo"),
    );
    expect(await within(dialog).findByText("private-reviewer")).toBeInTheDocument();
  });

  it("shows skill cards with preview markdown", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        skills: [
          {
            id: "focus",
            name: "focus",
            description: "Keep implementation focused",
            instructions: "# Focus Skill\n\nKeep implementation focused.\n\n- Scope\n- Verify",
            path: ".agents/skills/focus/SKILL.md",
            enabled: true,
          },
        ],
      }),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Skills");

    expect(await screen.findByText("focus")).toBeInTheDocument();
    expect(screen.getByText("Keep implementation focused")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Preview" }));

    const dialog = await screen.findByRole("dialog", { name: "focus" });
    expect(within(dialog).getByRole("heading", { name: "Focus Skill" })).toBeInTheDocument();
    expect(within(dialog).getByText("Keep implementation focused.")).toBeInTheDocument();
    expect(within(dialog).getByText("Scope")).toBeInTheDocument();
  });

  it("toggles individual and all skill enabled state", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        skills: [
          {
            id: "focus",
            name: "focus",
            description: "Keep implementation focused",
            instructions: "# Focus Skill",
            path: ".agents/skills/focus/SKILL.md",
            enabled: true,
          },
        ],
      }),
    );
    vi.mocked(setSkillEnabled).mockResolvedValue({
      skills: [
        {
          id: "focus",
          name: "focus",
          description: "Keep implementation focused",
          instructions: "# Focus Skill",
          path: ".agents/skills/focus/SKILL.md",
          enabled: false,
        },
      ],
      config_revision: "rev-2",
    });
    vi.mocked(setAllSkillsEnabled).mockResolvedValue({
      skills: [
        {
          id: "focus",
          name: "focus",
          description: "Keep implementation focused",
          instructions: "# Focus Skill",
          path: ".agents/skills/focus/SKILL.md",
          enabled: true,
        },
      ],
      config_revision: "rev-3",
    });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Skills");
    await user.click(await screen.findByRole("switch", { name: "Disable focus" }));
    await waitFor(() => expect(setSkillEnabled).toHaveBeenCalledWith("focus", false));
    await user.click(screen.getByRole("button", { name: "Enable all" }));
    await waitFor(() => expect(setAllSkillsEnabled).toHaveBeenCalledWith(true));
  });

  it("loads kits only when Add Kit opens and lets users retry the catalog", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchKits)
      .mockRejectedValueOnce(new Error("Catalog unavailable"))
      .mockResolvedValueOnce({ kits: [] });
    renderWithProviders(<SettingsPage />);
    await openSettingsTab(user, "Kits");
    const add = await screen.findByRole("button", { name: "Add Kit" });
    expect(fetchKits).not.toHaveBeenCalled();
    await user.click(add);
    await user.click(await screen.findByRole("button", { name: "Retry" }));
    expect(await screen.findByText("No kits available")).toBeInTheDocument();
    expect(installKit).not.toHaveBeenCalled();
  });

  it("blocks unsupported kits and requires a new review after conflicts change", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchKits).mockResolvedValue({ kits: [{ name: "coding", description: "Tools" }] });
    vi.mocked(installKit)
      .mockResolvedValueOnce({ revision: "old", applied: false, items: [
        { kind: "command", name: "ship", action: "skip" },
      ] })
      .mockRejectedValueOnce(new ApiError("Kit changed", 409))
      .mockResolvedValueOnce({ revision: "new", applied: false, items: [
        { kind: "command", name: "invalid.md", action: "unsupported" },
      ] });
    renderWithProviders(<SettingsPage />);
    await openSettingsTab(user, "Kits");
    await user.click(await screen.findByRole("button", { name: "Add Kit" }));
    await user.click(await screen.findByRole("button", { name: "Preview coding" }));
    const toggle = await screen.findByRole("switch", { name: "Overwrite conflicting items" });
    expect(screen.getByRole("button", { name: "Install kit" })).toBeDisabled();
    await user.click(toggle);
    await user.click(screen.getByRole("button", { name: "Install kit" }));
    await user.click(await screen.findByRole("button", { name: "Refresh preview" }));
    expect(await screen.findByText(/no supported items to install/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Install kit" })).toBeDisabled();
  });

  it("previews kits without writing and only overwrites conflicts on request", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchKits).mockResolvedValue({
      kits: [{ name: "coding", description: "Coding tools" }],
    });
    vi.mocked(installKit).mockImplementation(({ dry_run, force }) => Promise.resolve({
      revision: "reviewed",
      applied: !dry_run,
      items: [
        { kind: "skill", name: "review", action: "install" },
        { kind: "command", name: "ship", action: force ? "replace" : "skip" },
      ],
    }));
    renderWithProviders(<SettingsPage />);
    await openSettingsTab(user, "Kits");
    await user.click(await screen.findByRole("button", { name: "Add Kit" }));
    expect(await screen.findByRole("dialog", { name: "Add Project Kit" })).toBeInTheDocument();
    const preview = await screen.findByRole("button", { name: "Preview coding" });
    await user.click(preview);
    expect(await screen.findByText("Conflict · Skip")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(installKit).toHaveBeenCalledTimes(1);
    expect(installKit).toHaveBeenCalledWith({ kit_name: "coding", dry_run: true });
    await user.click(preview);
    await user.click(await screen.findByRole("switch", { name: "Overwrite conflicting items" }));
    await user.click(screen.getByRole("button", { name: "Install kit" }));
    expect(await screen.findByText("Overwritten")).toBeInTheDocument();
    expect(screen.getByText("Added")).toBeInTheDocument();
    expect(installKit).toHaveBeenLastCalledWith({ kit_name: "coding", dry_run: false, force: true, revision: "reviewed" });
  });

  it("does not fetch skill candidates until the add skill dialog opens", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Skills");

    expect(await screen.findByText("Project Skills")).toBeInTheDocument();
    expect(
      screen.getByText("Installed Agent Skills from .agents/skills"),
    ).toBeInTheDocument();
    expect(
      screen.queryByText(/New sessions see installed skills immediately/),
    ).not.toBeInTheDocument();
    expect(fetchSkillCandidates).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Add Skill" }));

    await waitFor(() => expect(fetchSkillCandidates).toHaveBeenCalledWith(null));
  });

  it("loads default skill candidates when opening Add Skill", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Skills");
    await user.click(await screen.findByRole("button", { name: "Add Skill" }));

    const dialog = await screen.findByRole("dialog", { name: "Add Project Skill" });
    expect(await within(dialog).findByText("repo-review")).toBeInTheDocument();
    expect(fetchSkillCandidates).toHaveBeenCalledWith(null);
  });

  it("installs a selected skill, refetches settings, and keeps the dialog open", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap)
      .mockResolvedValueOnce(makeConfigBootstrap())
      .mockResolvedValue(
        makeConfigBootstrap({
          config_revision: "rev-2",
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
        }),
      );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Skills");
    await user.click(await screen.findByRole("button", { name: "Add Skill" }));
    const dialog = await screen.findByRole("dialog", { name: "Add Project Skill" });
    await within(dialog).findByText("repo-review");
    await user.click(within(dialog).getByRole("button", { name: "Install" }));

    await waitFor(() =>
      expect(installSkill).toHaveBeenCalledWith({
        source: "https://github.com/pbi-agent/skills",
        skill_name: "repo-review",
      }),
    );
    await waitFor(() => expect(fetchConfigBootstrap).toHaveBeenCalledTimes(2));
    expect(
      await screen.findByText(".agents/skills/repo-review/SKILL.md"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("dialog", { name: "Add Project Skill" }),
    ).toBeInTheDocument();
    expect(await within(dialog).findByText("Installed")).toBeInTheDocument();
  });

  it("reveals Replace existing on skill install conflict and retries with force", async () => {
    const user = userEvent.setup();
    vi.mocked(installSkill)
      .mockRejectedValueOnce(new ApiError("Skill already installed", 409))
      .mockResolvedValueOnce({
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

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Skills");
    await user.click(await screen.findByRole("button", { name: "Add Skill" }));
    const dialog = await screen.findByRole("dialog", { name: "Add Project Skill" });
    await within(dialog).findByText("repo-review");
    await user.click(within(dialog).getByRole("button", { name: "Install" }));

    expect(await within(dialog).findByText("Skill already installed")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Replace existing" }));

    await waitFor(() =>
      expect(installSkill).toHaveBeenLastCalledWith({
        source: "https://github.com/pbi-agent/skills",
        skill_name: "repo-review",
        force: true,
      }),
    );
  });

  it("browses skill candidates from a custom source", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchSkillCandidates)
      .mockResolvedValueOnce({
        source: "https://github.com/pbi-agent/skills",
        ref: null,
        candidates: [],
      })
      .mockResolvedValueOnce({
        source: "owner/private-repo",
        ref: "main",
        candidates: [
          {
            name: "private-skill",
            description: "Private workflow",
            subpath: "skills/private-skill",
            installed: false,
          },
        ],
      });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Skills");
    await user.click(await screen.findByRole("button", { name: "Add Skill" }));
    const dialog = await screen.findByRole("dialog", { name: "Add Project Skill" });
    await waitFor(() => expect(fetchSkillCandidates).toHaveBeenCalledWith(null));

    await user.type(
      within(dialog).getByLabelText("Custom source"),
      "owner/private-repo",
    );
    await user.click(within(dialog).getByRole("button", { name: "Browse" }));

    await waitFor(() =>
      expect(fetchSkillCandidates).toHaveBeenLastCalledWith("owner/private-repo"),
    );
    expect(await within(dialog).findByText("private-skill")).toBeInTheDocument();
  });

  it("saves maintenance retention days", async () => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Maintenance");

    const input = await screen.findByLabelText("Retention days");
    expect(input).toHaveValue(30);
    await user.clear(input);
    await user.type(input, "14");
    const saveButton = screen.getByRole("button", { name: "Save Changes" });
    expect(saveButton).toHaveAttribute("data-settings-action-button");
    expect(saveButton).toHaveAttribute("data-variant", "ghost");
    expect(saveButton).toHaveAttribute("data-size", "sm");
    await user.click(saveButton);

    await waitFor(() => {
      expect(updateMaintenanceConfig).toHaveBeenCalledWith(14, "rev-1");
    });
  });

  it("rejects fractional maintenance retention days", async () => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Maintenance");

    const input = await screen.findByLabelText("Retention days");
    await user.clear(input);
    await user.type(input, "1.5");
    await user.click(screen.getByRole("button", { name: "Save Changes" }));

    expect(await screen.findByText("Retention days must be a whole number of at least 1.")).toBeInTheDocument();
    expect(updateMaintenanceConfig).not.toHaveBeenCalled();
  });

  it("renders the onboarding and empty-provider states when config is blank", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        providers: [],
        model_profiles: [],
        active_profile_id: null,
      }),
    );

    renderWithProviders(<SettingsPage />);

    expect(await screen.findByText(/First-time setup:/)).toBeInTheDocument();
    await openSettingsTab(user, "Providers");
    expect(screen.getByText("No providers configured")).toBeInTheDocument();
    await openSettingsTab(user, "Model Profiles");
    expect(screen.getByRole("button", { name: "Add Profile" })).toBeDisabled();
  });

  it("updates the active default profile through the API", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model Profiles");
    await screen.findByRole("button", { name: "Add Profile" });
    await selectRadixOption(
      user,
      screen.getByRole("combobox", { name: /active default profile/i }),
      "QA",
    );

    await waitFor(() =>
      expect(setActiveModelProfile).toHaveBeenCalledWith("qa", "rev-1"),
    );
  });

  it("saves the selected speech-to-text provider automatically", async () => {
    const user = userEvent.setup();
    const googleProvider = makeApiKeyProvider(
      "google-main",
      "Google Main",
      "google",
    );
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        providers: [...makeConfigBootstrap().providers, googleProvider],
        stt_provider_id: null,
      }),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Speech-to-text");
    const providerSelect = await screen.findByRole("combobox", {
      name: /speech-to-text provider/i,
    });
    const providerControl = providerSelect.closest("[data-settings-active-control]");
    expect(providerControl).not.toBeNull();
    expect(
      within(providerControl as HTMLElement).getByText("Active default"),
    ).toBeInTheDocument();
    expect(providerSelect).toHaveAttribute("data-settings-active-select");

    await selectRadixOption(user, providerSelect, "Google Main (Google)");

    expect(
      screen.queryByRole("button", { name: "Save Speech Provider" }),
    ).not.toBeInTheDocument();

    await waitFor(() =>
      expect(setSttProvider).toHaveBeenCalledWith("google-main", "rev-1"),
    );
  });

  it("selects a prompt enhancement model profile automatically", async () => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Prompt enhancement");
    const profileSelect = await screen.findByRole("combobox", {
      name: /prompt enhancement model profile/i,
    });
    const profileControl = profileSelect.closest("[data-settings-active-control]");
    expect(profileControl).not.toBeNull();
    expect(
      within(profileControl as HTMLElement).getByText("Current model"),
    ).toBeInTheDocument();

    await selectRadixOption(user, profileSelect, "Analysis (OpenAI Main)");

    await waitFor(() =>
      expect(setPromptEnhancementProfile).toHaveBeenCalledWith(
        "analysis",
        "rev-1",
      ),
    );
  });

  it("clears the prompt enhancement profile back to the current model", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({ prompt_enhancement_profile_id: "analysis" }),
    );
    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Prompt enhancement");
    const profileSelect = await screen.findByRole("combobox", {
      name: /prompt enhancement model profile/i,
    });
    await selectRadixOption(user, profileSelect, "Current model");

    await waitFor(() =>
      expect(setPromptEnhancementProfile).toHaveBeenCalledWith(null, "rev-1"),
    );
  });

  it("selects the on-device speech model and shows its download", async () => {
    const user = userEvent.setup();
    const missing = {
      state: "missing" as const,
      downloaded_bytes: 0,
      total_bytes: 515_000_000,
      error: null,
    };
    vi.mocked(fetchLocalSttStatus).mockResolvedValue(missing);
    vi.mocked(setSttProvider).mockImplementation(() => {
      vi.mocked(fetchConfigBootstrap).mockResolvedValue(
        makeConfigBootstrap({ stt_provider_id: "@local" }),
      );
      vi.mocked(fetchLocalSttStatus).mockResolvedValue({
        ...missing,
        state: "downloading",
        downloaded_bytes: 103_000_000,
      });
      return Promise.resolve({
        stt_provider_id: "@local",
        config_revision: "rev-2",
      });
    });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Speech-to-text");
    const providerSelect = await screen.findByRole("combobox", {
      name: /speech-to-text provider/i,
    });
    await selectRadixOption(user, providerSelect, "On this device (Parakeet v3)");

    await waitFor(() =>
      expect(setSttProvider).toHaveBeenCalledWith("@local", "rev-1"),
    );
    expect(
      await screen.findByText(/Downloading the speech model: 20% of 515 MB/),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("progressbar", { name: "Speech model download" }),
    ).toBeInTheDocument();
  });

  it("retries a failed on-device speech model download", async () => {
    const user = userEvent.setup();
    const failed = {
      state: "failed" as const,
      downloaded_bytes: 28_000_000,
      total_bytes: 515_000_000,
      error: "checksum mismatch",
    };
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({ stt_provider_id: "@local" }),
    );
    vi.mocked(fetchLocalSttStatus).mockResolvedValue(failed);
    vi.mocked(startLocalSttDownload).mockImplementation(() => {
      const ready = { ...failed, state: "ready" as const, error: null };
      vi.mocked(fetchLocalSttStatus).mockResolvedValue(ready);
      return Promise.resolve(ready);
    });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Speech-to-text");
    expect(
      await screen.findByText(
        "The speech model download failed: checksum mismatch.",
      ),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Retry download" }));

    expect(
      await screen.findByText(/The speech model is installed/),
    ).toBeInTheDocument();
    expect(startLocalSttDownload).toHaveBeenCalledTimes(1);
  });

  it("shows speech provider empty state when no STT provider has credentials", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        providers: [
          {
            ...makeConfigBootstrap().providers[0],
            has_secret: false,
          },
        ],
      }),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Speech-to-text");

    expect(
      await screen.findByText("No speech-to-text provider ready"),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "Add OpenAI, xAI, Google, Deepgram, or ElevenLabs provider credentials first.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/OpenAI Main \(OpenAI API\)/),
    ).toBeInTheDocument();
  });

  it("does not offer connected X account providers for speech-to-text", async () => {
    const user = userEvent.setup();
    const bootstrap = makeConfigBootstrap({
      providers: [
        {
          ...makeConfigBootstrap().providers[0],
          has_secret: false,
        },
        makeXaiAccountProvider(),
      ],
    });
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(withXaiMetadata(bootstrap));

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Speech-to-text");

    expect(
      await screen.findByText("No speech-to-text provider ready"),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("combobox", { name: /speech-to-text provider/i }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText(/X Account \(xAI\)/)).not.toBeInTheDocument();
  });

  it("renders provider capability badges in the provider list", async () => {
    const user = userEvent.setup();
    const elevenLabsProvider = makeApiKeyProvider(
      "elevenlabs-main",
      "ElevenLabs Main",
      "elevenlabs",
    );
    const xaiAccountProvider = makeXaiAccountProvider();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      withXaiMetadata(
        makeConfigBootstrap({
          providers: [
            ...makeConfigBootstrap().providers,
            elevenLabsProvider,
            xaiAccountProvider,
          ],
        }),
      ),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    const openAiCard = (await screen.findByText("OpenAI Main")).closest(
      "[data-settings-provider-card]",
    );
    const chatGptCard = (await screen.findByText("ChatGPT Main")).closest(
      "[data-settings-provider-card]",
    );
    const elevenLabsCard = (await screen.findByText("ElevenLabs Main")).closest(
      "[data-settings-provider-card]",
    );
    const xaiAccountCard = (await screen.findByText("X Account")).closest(
      "[data-settings-provider-card]",
    );

    expect(openAiCard).not.toBeNull();
    expect(chatGptCard).not.toBeNull();
    expect(elevenLabsCard).not.toBeNull();
    expect(xaiAccountCard).not.toBeNull();

    expect(
      within(openAiCard as HTMLElement).getByText("Model profiles"),
    ).toHaveAttribute("data-slot", "badge-label");
    expect(within(openAiCard as HTMLElement).getByText("STT")).toHaveAttribute(
      "data-slot",
      "badge-label",
    );

    expect(
      within(chatGptCard as HTMLElement).getByText("Model profiles"),
    ).toHaveAttribute("data-slot", "badge-label");
    expect(
      within(chatGptCard as HTMLElement).queryByText("STT"),
    ).not.toBeInTheDocument();

    expect(
      within(elevenLabsCard as HTMLElement).queryByText("Model profiles"),
    ).not.toBeInTheDocument();
    expect(
      within(elevenLabsCard as HTMLElement).getByText("STT"),
    ).toHaveAttribute("data-slot", "badge-label");
    expect(
      within(elevenLabsCard as HTMLElement).queryByText("STT-only"),
    ).not.toBeInTheDocument();

    expect(
      within(xaiAccountCard as HTMLElement).getByText("Model profiles"),
    ).toHaveAttribute("data-slot", "badge-label");
    expect(
      within(xaiAccountCard as HTMLElement).queryByText("STT"),
    ).not.toBeInTheDocument();
  });

  it("marks STT-only provider kinds in the Add Provider dropdown", async () => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    await user.click(await screen.findByRole("button", { name: "Add Provider" }));

    const dialog = await screen.findByRole("dialog", { name: "Add Provider" });
    await user.click(within(dialog).getByRole("combobox", { name: "Kind" }));

    const listbox = await screen.findByRole("listbox");
    const openAiOption = within(listbox)
      .getByText("OpenAI API")
      .closest('[role="option"]');
    const googleOption = within(listbox)
      .getByText("Google")
      .closest('[role="option"]');
    const deepgramOption = within(listbox)
      .getByText("Deepgram")
      .closest('[role="option"]');
    const elevenLabsOption = within(listbox)
      .getByText("ElevenLabs")
      .closest('[role="option"]');

    expect(openAiOption).not.toBeNull();
    expect(googleOption).not.toBeNull();
    expect(deepgramOption).not.toBeNull();
    expect(elevenLabsOption).not.toBeNull();

    expect(
      within(openAiOption as HTMLElement).queryByText("STT"),
    ).not.toBeInTheDocument();
    expect(
      within(googleOption as HTMLElement).queryByText("STT"),
    ).not.toBeInTheDocument();
    expect(
      within(deepgramOption as HTMLElement).getByText("STT"),
    ).toHaveAttribute("data-slot", "badge-label");
    expect(
      within(elevenLabsOption as HTMLElement).getByText("STT"),
    ).toHaveAttribute("data-slot", "badge-label");
  });

  it("disables adding model profiles when only STT-only providers exist", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        providers: [
          makeApiKeyProvider("deepgram-main", "Deepgram Main", "deepgram"),
        ],
        model_profiles: [],
        active_profile_id: null,
      }),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model Profiles");

    expect(await screen.findByRole("button", { name: "Add Profile" })).toBeDisabled();
    expect(screen.getAllByText(/Add an LLM provider/i).length).toBeGreaterThan(0);
  });

  it("excludes STT-only providers from the model profile provider picker", async () => {
    const user = userEvent.setup();
    const deepgramProvider = makeApiKeyProvider(
      "deepgram-main",
      "Deepgram Main",
      "deepgram",
    );
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        providers: [makeConfigBootstrap().providers[0], deepgramProvider],
      }),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model Profiles");
    await user.click(await screen.findByRole("button", { name: "Add Profile" }));

    const dialog = await screen.findByRole("dialog", { name: "Add Profile" });
    const providerSelect = within(dialog).getByRole("combobox", {
      name: "Provider",
    });
    const listbox = await openSelectListbox(user, providerSelect);
    expect(
      within(listbox).getByRole("option", {
        name: "OpenAI Main (OpenAI API)",
      }),
    ).toBeInTheDocument();
    expect(
      within(listbox).queryByRole("option", {
        name: "Deepgram Main (Deepgram)",
      }),
    ).not.toBeInTheDocument();
  });

  it("renders tool visibility metadata with standard badge styling", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model Profiles");

    const badges = await screen.findAllByText("Tools: shell, read_media, sub_agent");
    const badge = badges[0].closest('[data-slot="badge"]');
    expect(badge).toHaveAttribute("data-size", "meta");
    expect(badge).toHaveAttribute("data-variant", "secondary");
  });

  it("labels raw tools on profile cards", async () => {
    const user = userEvent.setup();
    const base = makeConfigBootstrap();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue({
      ...base,
      model_profiles: base.model_profiles.map((profile) => ({
        ...profile,
        allowed_tools: ["read_media", "shell"],
      })),
    });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model Profiles");

    expect((await screen.findAllByText("Tools: read_media, shell")).length).toBeGreaterThan(0);
  });

  it("opens the usage-limits dialog only for connected subscription providers", async () => {
    const user = userEvent.setup();
    const base = makeConfigBootstrap();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        providers: [
          base.providers[0],
          {
            ...base.providers[1],
            auth_status: {
              ...base.providers[1].auth_status,
              session_status: "connected",
              has_session: true,
              email: "user@example.com",
              plan_type: "Plus",
            },
          },
        ],
      }),
    );
    vi.mocked(fetchProviderUsageLimits).mockResolvedValue({
      provider_id: "chatgpt-main",
      provider_kind: "chatgpt",
      account_label: "user@example.com",
      plan_type: "Plus",
      fetched_at: "2026-05-01T00:00:00Z",
      buckets: [
        {
          id: "codex",
          label: "Codex",
          unlimited: false,
          overage_allowed: false,
          overage_count: 0,
          status: "warning",
          credits: { has_credits: true, unlimited: false, balance: "9.99" },
          windows: [
            {
              name: "5h",
              used_percent: 80,
              remaining_percent: 20,
              window_minutes: 300,
              resets_at: 1_800_000_000,
              reset_at_iso: null,
              used_requests: null,
              total_requests: null,
              remaining_requests: null,
            },
            {
              name: "weekly",
              used_percent: 35,
              remaining_percent: 65,
              window_minutes: 10_080,
              resets_at: 1_800_500_000,
              reset_at_iso: null,
              used_requests: null,
              total_requests: null,
              remaining_requests: null,
            },
          ],
        },
      ],
    });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    expect(await screen.findByText("ChatGPT Main")).toBeInTheDocument();

    // Usage data must NOT be fetched eagerly on render.
    expect(fetchProviderUsageLimits).not.toHaveBeenCalled();

    // API-key providers should not expose a Usage action.
    await openProviderActionMenu(user, "OpenAI Main");
    expect(
      screen.queryByRole("menuitem", { name: "Usage" }),
    ).not.toBeInTheDocument();
    await user.keyboard("{Escape}");

    await openProviderActionMenu(user, "ChatGPT Main");
    await user.click(screen.getByRole("menuitem", { name: "Usage" }));

    expect(
      await screen.findByRole("dialog", { name: /Usage & limits/i }),
    ).toBeInTheDocument();

    expect(fetchProviderUsageLimits).toHaveBeenCalledWith("chatgpt-main");
    expect(fetchProviderUsageLimits).not.toHaveBeenCalledWith("openai-main");

    expect(await screen.findByText("Codex")).toBeInTheDocument();
    expect(screen.getByText("5h limit")).toBeInTheDocument();
    expect(screen.getByText("weekly limit")).toBeInTheDocument();
    expect(screen.getByText(/Used 80%/)).toBeInTheDocument();
    expect(screen.getByText(/Used 35%/)).toBeInTheDocument();
    expect(screen.getByText("Credits: 9.99")).toBeInTheDocument();
  });

  it("shows provider auth controls and starts the browser auth flow", async () => {
    const user = userEvent.setup();
    const { queryClient } = renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    expect(await screen.findByText("ChatGPT Main")).toBeInTheDocument();
    await openProviderActionMenu(user, "ChatGPT Main");
    await user.click(screen.getByRole("menuitem", { name: "Connect" }));

    expect(await screen.findByText("Connect ChatGPT account")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Start browser sign-in" }));

    expect(startProviderAuthFlow).toHaveBeenCalledWith("chatgpt-main", "browser");
    expect(window.open).toHaveBeenCalledWith(
      "https://chatgpt.com/auth",
      "_blank",
      "noopener,noreferrer",
    );

    await user.click(screen.getByRole("button", { name: "Check status" }));

    await waitFor(() =>
      expect(fetchProviderAuthFlow).toHaveBeenCalledWith(
        "chatgpt-main",
        "flow-1",
      ),
    );
    await waitFor(() =>
      expect(queryClient.isFetching({ queryKey: ["config-bootstrap"] })).toBe(0),
    );
    expect(await screen.findByText(/Connected as user@example.com/)).toBeInTheDocument();
  });

  it("uses provider metadata to render a device-only Copilot auth flow", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        providers: [
          {
            id: "copilot-main",
            name: "Copilot Main",
            kind: "github_copilot",
            auth_mode: "copilot_account",
            responses_url: "https://api.githubcopilot.com/responses",
            generic_api_url: null,
            google_cloud_project: null,
            google_cloud_location: null,
            secret_source: "none",
            secret_env_var: null,
            has_secret: false,
            supports_stt: false,
            auth_status: {
              auth_mode: "copilot_account",
              backend: "github_copilot",
              session_status: "missing",
              has_session: false,
              can_refresh: false,
              account_id: null,
              email: null,
              plan_type: null,
              expires_at: null,
            },
          },
        ],
      }),
    );
    vi.mocked(startProviderAuthFlow).mockResolvedValue({
      provider: makeConfigBootstrap({
        providers: [
          {
            id: "copilot-main",
            name: "Copilot Main",
            kind: "github_copilot",
            auth_mode: "copilot_account",
            responses_url: "https://api.githubcopilot.com/responses",
            generic_api_url: null,
            google_cloud_project: null,
            google_cloud_location: null,
            secret_source: "none",
            secret_env_var: null,
            has_secret: false,
            supports_stt: false,
            auth_status: {
              auth_mode: "copilot_account",
              backend: "github_copilot",
              session_status: "missing",
              has_session: false,
              can_refresh: false,
              account_id: null,
              email: null,
              plan_type: null,
              expires_at: null,
            },
          },
        ],
      }).providers[0],
      auth_status: {
        auth_mode: "copilot_account",
        backend: "github_copilot",
        session_status: "missing",
        has_session: false,
        can_refresh: false,
        account_id: null,
        email: null,
        plan_type: null,
        expires_at: null,
      },
      flow: {
        flow_id: "copilot-flow-1",
        provider_id: "copilot-main",
        backend: "github_copilot",
        method: "device",
        status: "pending",
        authorization_url: null,
        callback_url: null,
        verification_url: "https://github.com/login/device",
        user_code: "ABCD-EFGH",
        interval_seconds: 5,
        error_message: null,
        created_at: "2026-04-18T00:00:00Z",
        updated_at: "2026-04-18T00:00:00Z",
      },
      session: null,
    });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    expect(await screen.findByText("Copilot Main")).toBeInTheDocument();
    await openProviderActionMenu(user, "Copilot Main");
    await user.click(screen.getByRole("menuitem", { name: "Connect" }));

    expect(
      await screen.findByText("Connect GitHub Copilot account"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Authorize Copilot Main with your GitHub Copilot subscription account."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Method")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Generate device code" }));
    expect(startProviderAuthFlow).toHaveBeenCalledWith("copilot-main", "device");
  });

  it("uses the standard task form shell for the provider form", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    await user.click(await screen.findByRole("button", { name: "Add Provider" }));

    const dialog = screen.getByRole("dialog", { name: "Add Provider" });
    expect(dialog.querySelector('[data-slot="dialog-title"]')).toHaveTextContent("Add Provider");
    expect(dialog.querySelector("[data-form-dialog-body]")).not.toBeNull();
    expect(document.querySelector('input[name="provider-name"]')).toHaveAttribute(
      "data-settings-input",
    );
    expect(within(dialog).getByRole("combobox", { name: "Kind" })).toHaveAttribute(
      "data-settings-select",
    );
    const credentialSource = document.querySelector("[data-settings-secret-mode-tabs]");
    expect(credentialSource).not.toBeNull();
    const [envVarSourceButton, apiKeySourceButton] = Array.from(
      credentialSource?.querySelectorAll('[data-slot="toggle-group-item"]') ?? [],
    );
    expect(envVarSourceButton).toHaveTextContent("Env var");
    expect(envVarSourceButton).toHaveAttribute("data-state", "on");
    await user.click(apiKeySourceButton as HTMLElement);
    expect(apiKeySourceButton).toHaveTextContent("API key");
    expect(apiKeySourceButton).toHaveAttribute("data-state", "on");
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveAttribute(
      "data-variant",
      "outline",
    );
    expect(screen.getByRole("button", { name: "Add Provider" })).toHaveAttribute(
      "data-variant",
      "default",
    );
  });

  it("uses provider kind labels and descriptions in the provider form", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    await user.click(await screen.findByRole("button", { name: "Add Provider" }));

    const menu = await openProviderKindMenu(user);
    expect(within(menu).getByText("OpenAI API")).toBeInTheDocument();
    expect(
      within(menu).getByText("ChatGPT Subscription"),
    ).toBeInTheDocument();
    expect(
      within(menu).getByText("GitHub Copilot Subscription"),
    ).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(screen.getByText("Uses an OpenAI API key.")).toBeInTheDocument();
  });

  it("configures Azure provider fields and saves the Azure URL", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        options: {
          ...makeConfigBootstrap().options,
          provider_kinds: ["openai", "azure", "chatgpt"],
        },
      }),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    await user.click(await screen.findByRole("button", { name: "Add Provider" }));
    await selectProviderKind(user, "Azure");

    expect(
      within(screen.getByRole("dialog", { name: "Add Provider" })).getByRole(
        "combobox",
        { name: "Kind" },
      ),
    ).toHaveTextContent("Azure");
    expect(screen.getByDisplayValue("AZURE_API_KEY")).toBeInTheDocument();
    expect(screen.getByText("Azure endpoint URL")).toBeInTheDocument();
    expect(
      screen.getByText(
        "Required. Routes by URL: /openai/v1/responses, /openai/v1, or /anthropic/v1/messages.",
      ),
    ).toBeInTheDocument();

    await user.type(screen.getByPlaceholderText("e.g. My OpenAI"), "Azure Main");
    await user.type(
      screen.getByPlaceholderText(
        "https://<resource>.openai.azure.com/openai/v1/responses",
      ),
      "https://example-resource.openai.azure.com/openai/v1/responses",
    );
    await user.click(screen.getByRole("button", { name: "Add Provider" }));

    await waitFor(() =>
      expect(createProvider).toHaveBeenCalledWith(
        {
          name: "Azure Main",
          kind: "azure",
          auth_mode: "api_key",
          api_key: null,
          api_key_env: "AZURE_API_KEY",
          responses_url:
            "https://example-resource.openai.azure.com/openai/v1/responses",
          generic_api_url: null,
          google_cloud_project: null,
          google_cloud_location: null,
        },
        "rev-1",
      ),
    );
  });

  it("configures Google GCP provider project and location fields", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        options: {
          ...makeConfigBootstrap().options,
          provider_kinds: ["openai", "google_gcp"],
          provider_metadata: {
            ...makeConfigBootstrap().options.provider_metadata,
            google_gcp: {
              label: "Google Cloud Vertex AI",
              description:
                "Uses Google Cloud Vertex AI with an API key, explicit bearer token, or Application Default Credentials.",
              default_auth_mode: "api_key",
              auth_modes: ["api_key"],
              auth_mode_metadata: {
                api_key: {
                  label: "API key",
                  account_label: null,
                  supported_methods: [],
                },
              },
              default_model: "gemini-2.5-flash",
              default_sub_agent_model: "gemini-2.5-flash",
              default_responses_url: "",
              default_generic_api_url: null,
              supports_responses_url: true,
              supports_generic_api_url: false,
              supports_service_tier: false,
              supports_image_inputs: true,
              supports_model_profiles: true,
              supports_stt: false,
            },
          },
        },
      }),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    await user.click(await screen.findByRole("button", { name: "Add Provider" }));
    await selectProviderKind(user, "Google Cloud Vertex AI");

    expect(screen.getByDisplayValue("GOOGLE_API_KEY")).toBeInTheDocument();
    expect(screen.getByText("Google Cloud project")).toBeInTheDocument();
    expect(screen.getByText("Google Cloud location")).toBeInTheDocument();

    await user.type(screen.getByPlaceholderText("e.g. My OpenAI"), "GCP Main");
    await user.type(screen.getByPlaceholderText("my-gcp-project"), "saved-project");
    await user.type(screen.getByPlaceholderText("global"), "us-east5");
    await user.click(screen.getByRole("button", { name: "Add Provider" }));

    await waitFor(() =>
      expect(createProvider).toHaveBeenCalledWith(
        {
          name: "GCP Main",
          kind: "google_gcp",
          auth_mode: "api_key",
          api_key: null,
          api_key_env: "GOOGLE_API_KEY",
          responses_url: null,
          generic_api_url: null,
          google_cloud_project: "saved-project",
          google_cloud_location: "us-east5",
        },
        "rev-1",
      ),
    );
  });

  it("opens provider auth immediately after creating a subscription-backed provider", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    await user.click(await screen.findByRole("button", { name: "Add Provider" }));
    await selectProviderKind(user, "ChatGPT Subscription");
    await user.type(screen.getByPlaceholderText("e.g. My OpenAI"), "ChatGPT Starter");

    expect(
      screen.getByText(
        "Save this provider to continue directly into sign-in for your ChatGPT subscription account.",
      ),
    ).toBeInTheDocument();

    vi.mocked(createProvider).mockResolvedValueOnce({
      provider: {
        id: "chatgpt-starter",
        name: "ChatGPT Starter",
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

    await user.click(screen.getByRole("button", { name: "Add Provider" }));

    await waitFor(() =>
      expect(createProvider).toHaveBeenCalledWith(
        {
          name: "ChatGPT Starter",
          kind: "chatgpt",
          auth_mode: "chatgpt_account",
          api_key: null,
          api_key_env: null,
          responses_url: null,
          generic_api_url: null,
          google_cloud_project: null,
          google_cloud_location: null,
        },
        "rev-1",
      ),
    );
    expect(await screen.findByText("Connect ChatGPT account")).toBeInTheDocument();
    expect(
      screen.getByText("Authorize ChatGPT Starter with your ChatGPT subscription account."),
    ).toBeInTheDocument();
  });

  it("refreshes settings after a manual auth status check completes the flow", async () => {
    const user = userEvent.setup();
    const refreshedBootstrap = makeConfigBootstrap({
      providers: [
        {
          ...makeConfigBootstrap().providers[0],
        },
        {
          ...makeConfigBootstrap().providers[1],
          auth_status: {
            ...makeConfigBootstrap().providers[1].auth_status,
            session_status: "connected",
            has_session: true,
            can_refresh: true,
            email: "user@example.com",
            plan_type: "plus",
          },
        },
      ],
    });
    vi.mocked(fetchConfigBootstrap)
      .mockResolvedValueOnce(makeConfigBootstrap())
      .mockResolvedValueOnce(refreshedBootstrap)
      .mockResolvedValue(refreshedBootstrap);

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    expect(await screen.findByText("ChatGPT Main")).toBeInTheDocument();
    expect(screen.getByText(/not connected/)).toBeInTheDocument();

    await openProviderActionMenu(user, "ChatGPT Main");
    await user.click(screen.getByRole("menuitem", { name: "Connect" }));
    await user.click(screen.getByRole("button", { name: "Start browser sign-in" }));
    await user.click(screen.getByRole("button", { name: "Check status" }));

    expect(await screen.findByText(/Connected as user@example.com/)).toBeInTheDocument();
    expect((await screen.findAllByText(/user@example\.com/)).length).toBeGreaterThanOrEqual(1);
    expect(fetchConfigBootstrap).toHaveBeenCalledTimes(2);
  });

  it("allows closing the auth modal while completion refresh is still in flight", async () => {
    const user = userEvent.setup();
    let resolveRefresh!: (value: ConfigBootstrapPayload) => void;
    const pendingRefresh = new Promise<ConfigBootstrapPayload>((resolve) => {
      resolveRefresh = resolve;
    });
    vi.mocked(fetchConfigBootstrap)
      .mockResolvedValueOnce(makeConfigBootstrap())
      .mockReturnValueOnce(pendingRefresh)
      .mockResolvedValue(makeConfigBootstrap());

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    expect(await screen.findByText("ChatGPT Main")).toBeInTheDocument();
    await openProviderActionMenu(user, "ChatGPT Main");
    await user.click(screen.getByRole("menuitem", { name: "Connect" }));
    await user.click(screen.getByRole("button", { name: "Start browser sign-in" }));
    await user.click(screen.getByRole("button", { name: "Check status" }));

    expect(await screen.findByText(/Connected as user@example.com/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Done" })).toBeEnabled();
    await user.click(screen.getByRole("button", { name: "Done" }));
    await waitFor(() =>
      expect(screen.queryByText("Connect ChatGPT account")).not.toBeInTheDocument(),
    );

    resolveRefresh(makeConfigBootstrap());
  });

  it("refreshes and disconnects provider auth from the provider card", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        providers: [
          makeConfigBootstrap().providers[0],
          {
            ...makeConfigBootstrap().providers[1],
            auth_status: {
              ...makeConfigBootstrap().providers[1].auth_status,
              session_status: "connected",
              has_session: true,
              can_refresh: true,
            },
          },
        ],
      }),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    await screen.findByText("ChatGPT Main");
    await openProviderActionMenu(user, "ChatGPT Main");
    await user.click(screen.getByRole("menuitem", { name: "Refresh" }));
    await waitFor(() =>
      expect(refreshProviderAuth).toHaveBeenCalledWith("chatgpt-main"),
    );

    await openProviderActionMenu(user, "ChatGPT Main");
    await user.click(screen.getByRole("menuitem", { name: "Disconnect" }));
    await waitFor(() =>
      expect(logoutProviderAuth).toHaveBeenCalledWith("chatgpt-main"),
    );
  });

  it("does not show usage limits for connected X account providers", async () => {
    const user = userEvent.setup();
    const bootstrap = makeConfigBootstrap({
      providers: [...makeConfigBootstrap().providers, makeXaiAccountProvider()],
    });
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      withXaiMetadata(bootstrap, false),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    await screen.findByText("X Account");
    await openProviderActionMenu(user, "X Account");

    expect(
      screen.queryByRole("menuitem", { name: "Usage" }),
    ).not.toBeInTheDocument();
    expect(fetchProviderUsageLimits).not.toHaveBeenCalled();
  });

  it("fetches provider models when the profile modal opens and when the provider changes", async () => {
    const user = userEvent.setup();
    const bootstrap = makeConfigBootstrap({
      providers: [
        ...makeConfigBootstrap().providers,
        {
          id: "azure-main",
          name: "Azure Main",
          kind: "azure",
          auth_mode: "api_key",
          responses_url:
            "https://example-resource.openai.azure.com/openai/v1/responses",
          generic_api_url: null,
          google_cloud_project: null,
          google_cloud_location: null,
          secret_source: "env_var",
          secret_env_var: "AZURE_API_KEY",
          has_secret: true,
          supports_stt: false,
          auth_status: {
            auth_mode: "api_key",
            backend: null,
            session_status: "missing",
            has_session: false,
            can_refresh: false,
            account_id: null,
            email: null,
            plan_type: null,
            expires_at: null,
          },
        },
        {
          id: "xai-main",
          name: "xAI Main",
          kind: "xai",
          auth_mode: "api_key",
          responses_url: null,
          generic_api_url: null,
          google_cloud_project: null,
          google_cloud_location: null,
          secret_source: "env_var",
          secret_env_var: "XAI_API_KEY",
          has_secret: true,
          supports_stt: true,
          auth_status: {
            auth_mode: "api_key",
            backend: null,
            session_status: "missing",
            has_session: false,
            can_refresh: false,
            account_id: null,
            email: null,
            plan_type: null,
            expires_at: null,
          },
        },
      ],
      options: {
        ...makeConfigBootstrap().options,
        provider_kinds: ["openai", "azure", "xai"],
        provider_metadata: {
          ...makeConfigBootstrap().options.provider_metadata,
          xai: {
            label: "xAI",
            description: "Uses an xAI API key.",
            default_auth_mode: "api_key",
            auth_modes: ["api_key"],
            auth_mode_metadata: {
              api_key: {
                label: "API key",
                account_label: null,
                supported_methods: [],
              },
            },
            default_model: "grok-4.20",
            default_sub_agent_model: "grok-4.1-fast",
            default_responses_url: "https://api.x.ai/v1/responses",
            default_generic_api_url: null,
            supports_responses_url: true,
            supports_generic_api_url: false,
            supports_service_tier: false,
            supports_image_inputs: false,
            supports_model_profiles: true,
            supports_stt: false,
          },
        },
      },
    });
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(bootstrap);
    vi.mocked(fetchProviderModels)
      .mockResolvedValueOnce({
        provider_id: "openai-main",
        provider_kind: "openai",
        discovery_supported: true,
        manual_entry_required: false,
        models: [],
        error: null,
      })
      .mockResolvedValueOnce({
        provider_id: "xai-main",
        provider_kind: "xai",
        discovery_supported: true,
        manual_entry_required: false,
        models: [],
        error: null,
      })
      .mockResolvedValueOnce({
        provider_id: "azure-main",
        provider_kind: "azure",
        discovery_supported: false,
        manual_entry_required: true,
        models: [],
        error: null,
      });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model Profiles");
    await user.click(await screen.findByRole("button", { name: "Add Profile" }));
    await waitFor(() =>
      expect(fetchProviderModels).toHaveBeenCalledWith("openai-main"),
    );

    const providerSelect = screen.getByRole("combobox", { name: "Provider" });
    await selectRadixOption(user, providerSelect, "xAI Main (xAI)");

    await waitFor(() =>
      expect(fetchProviderModels).toHaveBeenCalledWith("xai-main"),
    );

    await selectRadixOption(user, providerSelect, "Azure Main (Azure)");

    await waitFor(() =>
      expect(fetchProviderModels).toHaveBeenCalledWith("azure-main"),
    );
    expect(
      screen.getByText(
        "Enter your Azure deployment name. Model discovery is not available for Azure — use a custom value.",
      ),
    ).toBeInTheDocument();
  });

  it("uses the standard task form shell for the profile form", async () => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model Profiles");
    await user.click(await screen.findByRole("button", { name: "Add Profile" }));

    const dialog = screen.getByRole("dialog", { name: "Add Profile" });
    expect(dialog.querySelector('[data-slot="dialog-title"]')).toHaveTextContent("Add Profile");
    expect(dialog.querySelector("[data-form-dialog-body]")).not.toBeNull();
    expect(document.querySelector('input[name="profile-name"]')).toHaveAttribute(
      "data-settings-input",
    );
    expect(within(dialog).getByRole("combobox", { name: "Provider" })).toHaveAttribute(
      "data-settings-select",
    );
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveAttribute(
      "data-variant",
      "outline",
    );
    expect(screen.getByRole("button", { name: "Add Profile" })).toHaveAttribute(
      "data-variant",
      "default",
    );
  });

  it("renders fetched provider models as dropdowns in the profile modal", async () => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model Profiles");
    await user.click(await screen.findByRole("button", { name: "Add Profile" }));

    await waitFor(() =>
      expect(fetchProviderModels).toHaveBeenCalledWith("openai-main"),
    );

    const dialog = screen.getByRole("dialog", { name: "Add Profile" });
    const modelSelect = within(dialog).getByRole("combobox", { name: "Model" });
    const subAgentModelSelect = within(dialog).getByRole("combobox", {
      name: "Sub-agent model",
    });

    let listbox = await openSelectListbox(user, modelSelect);
    expect(
      within(listbox).getByRole("option", { name: "GPT-5.4 (gpt-5.4)" }),
    ).toBeInTheDocument();
    expect(
      within(listbox).getByRole("option", {
        name: "GPT-5.4 mini (gpt-5.4-mini)",
      }),
    ).toBeInTheDocument();
    await user.keyboard("{Escape}");

    listbox = await openSelectListbox(user, subAgentModelSelect);
    expect(
      within(listbox).getByRole("option", { name: "GPT-5.4 (gpt-5.4)" }),
    ).toBeInTheDocument();
    expect(
      within(listbox).getByRole("option", {
        name: "GPT-5.4 mini (gpt-5.4-mini)",
      }),
    ).toBeInTheDocument();
  });

  it("uses model reasoning efforts, generic fallback, and custom values", async () => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model Profiles");
    await user.click(await screen.findByRole("button", { name: "Add Profile" }));
    await waitFor(() =>
      expect(fetchProviderModels).toHaveBeenCalledWith("openai-main"),
    );

    const reasoningSelect = screen.getByRole("combobox", {
      name: "Reasoning effort",
    });
    let listbox = await openSelectListbox(user, reasoningSelect);
    expect(
      within(listbox).getByRole("option", { name: "xhigh" }),
    ).toBeInTheDocument();
    expect(
      within(listbox).queryByRole("option", { name: "minimal" }),
    ).not.toBeInTheDocument();
    await user.keyboard("{Escape}");

    await selectRadixOption(
      user,
      screen.getByRole("combobox", { name: "Model" }),
      "GPT-5.4 mini (gpt-5.4-mini)",
    );

    listbox = await openSelectListbox(user, reasoningSelect);
    expect(
      within(listbox).getByRole("option", { name: "minimal" }),
    ).toBeInTheDocument();
    expect(
      within(listbox).queryByRole("option", { name: "xhigh" }),
    ).not.toBeInTheDocument();
    await user.keyboard("{Escape}");

    await selectRadixOption(
      user,
      screen.getByRole("combobox", { name: "Model" }),
      "GPT-5.4 (gpt-5.4)",
    );
    await selectRadixOption(
      user,
      screen.getByRole("combobox", { name: "Sub-agent model" }),
      "GPT-5.4 mini (gpt-5.4-mini)",
    );

    listbox = await openSelectListbox(user, reasoningSelect);
    expect(
      within(listbox).getByRole("option", { name: "low" }),
    ).toBeInTheDocument();
    expect(
      within(listbox).queryByRole("option", { name: "minimal" }),
    ).not.toBeInTheDocument();
    expect(
      within(listbox).queryByRole("option", { name: "xhigh" }),
    ).not.toBeInTheDocument();
    await user.keyboard("{Escape}");

    const reasoningField = reasoningSelect.closest('[data-slot="field"]');
    expect(reasoningField).not.toBeNull();
    await user.click(
      within(reasoningField as HTMLElement).getByRole("button", {
        name: "Custom value",
      }),
    );
    const customInput = within(reasoningField as HTMLElement).getByRole(
      "textbox",
    );
    await user.type(customInput, "focused");
    expect(customInput).toHaveValue("focused");
  });

  it("stores OpenAI reasoning mode for models that support it", async () => {
    const user = userEvent.setup();
    vi.mocked(createModelProfile).mockResolvedValue({
      model_profile: makeConfigBootstrap().model_profiles[0],
      config_revision: "rev-2",
    });
    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model Profiles");
    await user.click(await screen.findByRole("button", { name: "Add Profile" }));
    await waitFor(() =>
      expect(fetchProviderModels).toHaveBeenCalledWith("openai-main"),
    );

    expect(
      screen.queryByRole("combobox", { name: "Reasoning mode" }),
    ).not.toBeInTheDocument();
    await user.type(
      document.querySelector<HTMLInputElement>('input[name="profile-name"]')!,
      "GPT-5.6 Pro",
    );
    await selectRadixOption(
      user,
      screen.getByRole("combobox", { name: "Model" }),
      "GPT-5.6 Sol (gpt-5.6-sol)",
    );

    const modeSelect = screen.getByRole("combobox", {
      name: "Reasoning mode",
    });
    const listbox = await openSelectListbox(user, modeSelect);
    expect(
      within(listbox).getByRole("option", { name: "standard" }),
    ).toBeInTheDocument();
    expect(
      within(listbox).getByRole("option", { name: "pro" }),
    ).toBeInTheDocument();
    await user.keyboard("{Escape}");
    await selectRadixOption(user, modeSelect, "pro");
    await user.click(screen.getByRole("button", { name: "Add Profile" }));

    await waitFor(() =>
      expect(createModelProfile).toHaveBeenCalledWith(
        expect.objectContaining({
          model: "gpt-5.6-sol",
          reasoning_mode: "pro",
        }),
        "rev-1",
      ),
    );
  });

  it("does not offer OpenAI reasoning modes for unknown custom models", async () => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model Profiles");
    await user.click(await screen.findByRole("button", { name: "Add Profile" }));
    await waitFor(() =>
      expect(fetchProviderModels).toHaveBeenCalledWith("openai-main"),
    );

    const modelField = screen
      .getByRole("combobox", { name: "Model" })
      .closest('[data-slot="field"]');
    expect(modelField).not.toBeNull();
    await user.click(
      within(modelField as HTMLElement).getByRole("button", {
        name: "Custom value",
      }),
    );
    await user.type(
      within(modelField as HTMLElement).getByRole("textbox"),
      "future-openai-model",
    );

    expect(
      screen.queryByRole("combobox", { name: "Reasoning mode" }),
    ).not.toBeInTheDocument();
  });

  it("leaves the sub-agent model blank so the main profile model is used", async () => {
    const user = userEvent.setup();
    vi.mocked(createModelProfile).mockResolvedValue({
      model_profile: makeConfigBootstrap().model_profiles[0],
      config_revision: "rev-2",
    });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model Profiles");
    await user.click(await screen.findByRole("button", { name: "Add Profile" }));
    await waitFor(() =>
      expect(fetchProviderModels).toHaveBeenCalledWith("openai-main"),
    );

    await user.type(
      document.querySelector<HTMLInputElement>('input[name="profile-name"]')!,
      "Opus",
    );
    await selectRadixOption(
      user,
      screen.getByRole("combobox", { name: "Model" }),
      "GPT-5.4 (gpt-5.4)",
    );
    expect(
      await screen.findByText("Leave blank to use this profile's main model."),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("combobox", { name: "Sub-agent model" }),
    ).toHaveTextContent("Profile main model");

    await user.click(screen.getByRole("button", { name: "Add Profile" }));

    await waitFor(() =>
      expect(createModelProfile).toHaveBeenCalledWith(
        expect.objectContaining({
          model: "gpt-5.4",
          sub_agent_model: null,
        }),
        "rev-1",
      ),
    );
  });

  it("saves custom tool visibility for model profiles", async () => {
    const user = userEvent.setup();
    vi.mocked(createModelProfile).mockResolvedValue({
      model_profile: makeConfigBootstrap().model_profiles[0],
      config_revision: "rev-2",
    });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model Profiles");
    await user.click(await screen.findByRole("button", { name: "Add Profile" }));

    await user.type(
      document.querySelector<HTMLInputElement>('input[name="profile-name"]')!,
      "Read Web Shell",
    );
    expect(
      screen.queryByLabelText("Show all built-in tool groups"),
    ).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Web search")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Compact tail turns")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Tail token budget")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Tool output cap")).not.toBeInTheDocument();
    for (const name of ["shell", "read_media", "sub_agent"]) {
      expect(screen.getByLabelText(name)).toBeChecked();
    }
    expect(screen.queryByLabelText("ask_user")).not.toBeInTheDocument();
    for (const name of ["web_search", "read_web_url"]) {
      expect(screen.getByLabelText(name)).not.toBeChecked();
    }
    await user.click(screen.getByLabelText("web_search"));
    await user.click(screen.getByLabelText("sub_agent"));
    await user.click(screen.getByRole("button", { name: "Add Profile" }));

    await waitFor(() =>
      expect(createModelProfile).toHaveBeenCalledWith(
        expect.objectContaining({
          allowed_tools: ["shell", "read_media", "web_search"],
        }),
        "rev-1",
      ),
    );
    const payload = vi.mocked(createModelProfile).mock.calls.at(-1)?.[0];
    expect(payload).not.toHaveProperty("compact_tail_turns");
    expect(payload).not.toHaveProperty("compact_preserve_recent_tokens");
    expect(payload).not.toHaveProperty("compact_tool_output_max_chars");
  });

  it("falls back to text input when provider model discovery fails", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchProviderModels).mockResolvedValue({
      provider_id: "openai-main",
      provider_kind: "openai",
      discovery_supported: true,
      manual_entry_required: true,
      models: [],
      error: {
        code: "auth_required",
        message: "Missing authentication for provider 'openai'.",
        status_code: null,
      },
    });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model Profiles");
    await user.click(await screen.findByRole("button", { name: "Add Profile" }));

    await screen.findByText("Missing authentication for provider 'openai'.");
    expect(document.querySelector('input[name="model"]')).not.toBeNull();
    expect(
      screen.queryByRole("combobox", { name: "Model" }),
    ).not.toBeInTheDocument();
  });

  it("keeps an existing unknown model editable when discovery does not return it", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        model_profiles: [
          {
            ...makeConfigBootstrap().model_profiles[0],
            id: "legacy",
            name: "Legacy",
            model: "legacy-model",
            sub_agent_model: "legacy-sub-agent",
          },
        ],
      }),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model Profiles");
    await screen.findByRole("button", { name: "Add Profile" });
    await user.click(screen.getByRole("button", { name: "Edit" }));

    await waitFor(() =>
      expect(fetchProviderModels).toHaveBeenCalledWith("openai-main"),
    );

    const modelInput = document.querySelector<HTMLInputElement>(
      'input[name="model"]',
    );
    const subAgentModelInput = document.querySelector<HTMLInputElement>(
      'input[name="sub-agent-model"]',
    );
    expect(modelInput?.value).toBe("legacy-model");
    expect(subAgentModelInput?.value).toBe("legacy-sub-agent");
  });

  it("preserves an existing reasoning mode when discovery is unavailable", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        model_profiles: [
          {
            ...makeConfigBootstrap().model_profiles[0],
            id: "pro",
            name: "Pro",
            model: "gpt-5.6-sol",
            reasoning_mode: "pro",
          },
        ],
      }),
    );
    vi.mocked(fetchProviderModels).mockResolvedValue({
      provider_id: "openai-main",
      provider_kind: "openai",
      discovery_supported: true,
      manual_entry_required: true,
      models: [],
      error: {
        code: "auth_required",
        message: "Missing authentication for provider 'openai'.",
        status_code: null,
      },
    });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model Profiles");
    await screen.findByRole("button", { name: "Add Profile" });
    await user.click(screen.getByRole("button", { name: "Edit" }));
    await screen.findByText("Missing authentication for provider 'openai'.");
    await user.type(
      document.querySelector<HTMLInputElement>('input[name="profile-name"]')!,
      " Updated",
    );
    await user.click(screen.getByRole("button", { name: "Save Changes" }));

    await waitFor(() =>
      expect(updateModelProfile).toHaveBeenCalledWith(
        "pro",
        expect.objectContaining({
          name: "Pro Updated",
          model: "gpt-5.6-sol",
          reasoning_mode: "pro",
        }),
        "rev-1",
      ),
    );
  });

  it("shows the stale-config banner when the active profile update conflicts", async () => {
    const user = userEvent.setup();
    vi.mocked(setActiveModelProfile).mockRejectedValue(
      new ApiError("Config has changed on disk.", 409),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model Profiles");
    await screen.findByRole("button", { name: "Add Profile" });
    await selectRadixOption(
      user,
      screen.getByRole("combobox", { name: /active default profile/i }),
      "QA",
    );

    expect(
      await screen.findByText(
        "Settings were changed while you were editing. Please review and resubmit.",
      ),
    ).toBeInTheDocument();
  });

  it("renders a settings load error when bootstrap fails", async () => {
    vi.mocked(fetchConfigBootstrap).mockRejectedValue(new Error("boom"));

    renderWithProviders(<SettingsPage />);

    expect(await screen.findByText(/Failed to load settings:/)).toBeInTheDocument();
    expect(screen.getByText(/boom/)).toBeInTheDocument();
  });

  describe.each([
    {
      kind: "Skill",
      tab: "Skills",
      sourceUrl: "https://github.com/pbi-agent/skills",
      rowText: (id: string) => id,
      itemPath: (id: string) => `.agents/skills/${id}/SKILL.md`,
      installArgs: (id: string) => ({ skill_name: id }),
      install: installSkill,
      mock(options: InstallScenario) {
        let skills = options.existing.map((id) => ({
          id,
          name: id,
          description: `${id} description`,
          instructions: `# ${id}`,
          path: this.itemPath(id),
          enabled: true,
        }));
        vi.mocked(fetchConfigBootstrap).mockImplementation(() =>
          Promise.resolve(makeConfigBootstrap({ skills })),
        );
        vi.mocked(fetchSkillCandidates).mockResolvedValue({
          source: this.sourceUrl,
          ref: null,
          candidates: options.candidates.map((id) => ({
            name: id,
            description: `${id} description`,
            subpath: null,
            installed: options.existing.includes(id),
          })),
        });
        vi.mocked(installSkill).mockImplementation((request) => {
          const id = request.skill_name;
          if (id === options.failing) {
            return Promise.reject(new ApiError("Install failed", 500));
          }
          skills = [
            ...skills.filter((item) => item.id !== id),
            {
              id,
              name: id,
              description: `${id} description`,
              instructions: `# ${id}`,
              path: this.itemPath(id),
              enabled: true,
            },
          ];
          return Promise.resolve({
            installed: {
              name: id,
              install_path: `.agents/skills/${id}`,
              source: this.sourceUrl,
              ref: null,
              subpath: null,
            },
            skills,
            config_revision: "rev-2",
          });
        });
      },
    },
    {
      kind: "Command",
      tab: "Commands",
      sourceUrl: "https://github.com/pbi-agent/commands",
      rowText: (id: string) => `/${id}`,
      itemPath: (id: string) => `.agents/commands/${id}.md`,
      installArgs: (id: string) => ({ command_name: id }),
      install: installCommand,
      mock(options: InstallScenario) {
        const makeItem = (id: string) => ({
          id,
          name: id,
          slash_alias: `/${id}`,
          description: `${id} description`,
          instructions: `# ${id}`,
          path: this.itemPath(id),
          model_profile_id: null,
          allowed_tools: null,
          skills: null,
          sub_agents: null,
        });
        let commands = options.existing.map(makeItem);
        vi.mocked(fetchConfigBootstrap).mockImplementation(() =>
          Promise.resolve(makeConfigBootstrap({ commands })),
        );
        vi.mocked(fetchCommandCandidates).mockResolvedValue({
          source: this.sourceUrl,
          ref: null,
          candidates: options.candidates.map((id) => ({
            name: `${id} command`,
            command_id: id,
            slash_alias: `/${id}`,
            description: `${id} description`,
            model_profile_id: null,
            subpath: null,
            installed: options.existing.includes(id),
          })),
        });
        vi.mocked(installCommand).mockImplementation((request) => {
          const id = request.command_name;
          if (id === options.failing) {
            return Promise.reject(new ApiError("Install failed", 500));
          }
          commands = [...commands.filter((item) => item.id !== id), makeItem(id)];
          return Promise.resolve({
            installed: {
              command_id: id,
              slash_alias: `/${id}`,
              install_path: this.itemPath(id),
              source: this.sourceUrl,
              ref: null,
              subpath: null,
            },
            commands,
            config_revision: "rev-2",
          });
        });
      },
    },
    {
      kind: "Agent",
      tab: "Agents",
      sourceUrl: "https://github.com/pbi-agent/agents",
      rowText: (id: string) => id,
      itemPath: (id: string) => `.agents/agents/${id}.md`,
      installArgs: (id: string) => ({ agent_name: id }),
      install: installAgent,
      mock(options: InstallScenario) {
        const makeItem = (id: string) => ({
          id,
          name: id,
          description: `${id} description`,
          instructions: `${id} instructions`,
          path: this.itemPath(id),
          model_profile_id: null,
          allowed_tools: null,
          skills: null,
          commands: null,
          sub_agents: null,
          enabled: true,
        });
        let agents = options.existing.map(makeItem);
        vi.mocked(fetchConfigBootstrap).mockImplementation(() =>
          Promise.resolve(makeConfigBootstrap({ agents })),
        );
        vi.mocked(fetchAgentCandidates).mockResolvedValue({
          source: this.sourceUrl,
          ref: null,
          candidates: options.candidates.map((id) => ({
            agent_name: id,
            description: `${id} description`,
            model_profile_id: null,
            subpath: null,
            installed: options.existing.includes(id),
          })),
        });
        vi.mocked(installAgent).mockImplementation((request) => {
          const id = request.agent_name;
          if (id === options.failing) {
            return Promise.reject(new ApiError("Install failed", 500));
          }
          agents = [...agents.filter((item) => item.id !== id), makeItem(id)];
          return Promise.resolve({
            installed: {
              agent_name: id,
              install_path: this.itemPath(id),
              source: this.sourceUrl,
              ref: null,
              subpath: null,
            },
            agents,
            config_revision: "rev-2",
          });
        });
      },
    },
  ])("Add $kind dialog multi-install", (scenario) => {
    async function openAddDialog(user: ReturnType<typeof userEvent.setup>) {
      renderWithProviders(<SettingsPage />);
      await openSettingsTab(user, scenario.tab);
      await user.click(
        await screen.findByRole("button", { name: `Add ${scenario.kind}` }),
      );
      return screen.findByRole("dialog", {
        name: `Add Project ${scenario.kind}`,
      });
    }

    async function findRow(dialog: HTMLElement, id: string) {
      const label = await within(dialog).findByText(scenario.rowText(id));
      const row = label.closest<HTMLElement>("[data-candidate-row]");
      expect(row).not.toBeNull();
      return row as HTMLElement;
    }

    it("stays open after an install so another candidate can be installed", async () => {
      const user = userEvent.setup();
      scenario.mock({ existing: [], candidates: ["alpha", "beta"] });
      const dialog = await openAddDialog(user);

      const alphaRow = await findRow(dialog, "alpha");
      await user.click(within(alphaRow).getByRole("button", { name: "Install" }));

      expect(await within(alphaRow).findByText("Installed")).toBeInTheDocument();
      expect(within(alphaRow).getByRole("button", { name: "Replace" })).toBeEnabled();
      expect(dialog).toBeInTheDocument();
      expect(
        await screen.findByText(scenario.itemPath("alpha")),
      ).toBeInTheDocument();

      const betaRow = await findRow(dialog, "beta");
      await user.click(within(betaRow).getByRole("button", { name: "Install" }));

      expect(await within(betaRow).findByText("Installed")).toBeInTheDocument();
      expect(scenario.install).toHaveBeenCalledTimes(2);
      expect(scenario.install).toHaveBeenLastCalledWith({
        source: scenario.sourceUrl,
        ...scenario.installArgs("beta"),
      });
      expect(
        await screen.findByText(scenario.itemPath("beta")),
      ).toBeInTheDocument();
      expect(
        screen.getByRole("dialog", { name: `Add Project ${scenario.kind}` }),
      ).toBeInTheDocument();
    });

    it("marks candidates that already exist in the project as Installed", async () => {
      const user = userEvent.setup();
      scenario.mock({ existing: ["alpha"], candidates: ["alpha", "beta"] });
      const dialog = await openAddDialog(user);

      const alphaRow = await findRow(dialog, "alpha");
      expect(within(alphaRow).getByText("Installed")).toBeInTheDocument();
      expect(within(alphaRow).queryByRole("button", { name: "Install" })).toBeNull();
      expect(within(alphaRow).getByRole("button", { name: "Replace" })).toBeEnabled();

      const betaRow = await findRow(dialog, "beta");
      expect(within(betaRow).getByRole("button", { name: "Install" })).toBeEnabled();
    });

    it("reinstalls an Installed candidate after confirming Replace and stays open", async () => {
      const user = userEvent.setup();
      scenario.mock({ existing: ["alpha"], candidates: ["alpha"] });
      const dialog = await openAddDialog(user);

      const alphaRow = await findRow(dialog, "alpha");
      await user.click(within(alphaRow).getByRole("button", { name: "Replace" }));
      const confirm = await screen.findByRole("alertdialog", {
        name: new RegExp(`^Replace ${scenario.kind.toLowerCase()} "alpha`),
      });
      expect(scenario.install).not.toHaveBeenCalled();
      await user.click(within(confirm).getByRole("button", { name: "Replace" }));

      await waitFor(() =>
        expect(scenario.install).toHaveBeenCalledWith({
          source: scenario.sourceUrl,
          ...scenario.installArgs("alpha"),
          force: true,
        }),
      );
      expect(
        await within(alphaRow).findByRole("button", { name: "Replace" }),
      ).toBeEnabled();
      expect(within(alphaRow).getByText("Installed")).toBeInTheDocument();
      expect(
        screen.getByRole("dialog", { name: `Add Project ${scenario.kind}` }),
      ).toBeInTheDocument();
    });

    it("does not reinstall when the Replace confirmation is cancelled", async () => {
      const user = userEvent.setup();
      scenario.mock({ existing: ["alpha"], candidates: ["alpha"] });
      const dialog = await openAddDialog(user);

      const alphaRow = await findRow(dialog, "alpha");
      await user.click(within(alphaRow).getByRole("button", { name: "Replace" }));
      const confirm = await screen.findByRole("alertdialog");
      await user.click(within(confirm).getByRole("button", { name: "Cancel" }));

      await waitFor(() =>
        expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument(),
      );
      expect(scenario.install).not.toHaveBeenCalled();
      expect(within(alphaRow).getByText("Installed")).toBeInTheDocument();
    });

    it("shows a failed install in the open dialog without marking the row Installed", async () => {
      const user = userEvent.setup();
      scenario.mock({ existing: [], candidates: ["alpha"], failing: "alpha" });
      const dialog = await openAddDialog(user);

      const alphaRow = await findRow(dialog, "alpha");
      await user.click(within(alphaRow).getByRole("button", { name: "Install" }));

      expect(await within(dialog).findByText("Install failed")).toBeInTheDocument();
      expect(
        screen.getByRole("dialog", { name: `Add Project ${scenario.kind}` }),
      ).toBeInTheDocument();
      expect(within(alphaRow).getByRole("button", { name: "Install" })).toBeEnabled();
      expect(within(alphaRow).queryByText("Installed")).toBeNull();
    });
  });
});
