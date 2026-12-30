import { Route, Routes } from "react-router-dom";
import { act, screen } from "@testing-library/react";
import type { UserEvent } from "@testing-library/user-event";
import type { ReactNode } from "react";
import { AppSidebarLayout } from "../AppSidebar";
import { SessionPage } from "./SessionPage";
import { renderWithProviders } from "../../test/render";
import {
  cancelQueuedFollowUp,
  createSession,
  enhancePrompt,
  expandSessionInput,
  fetchBootstrap,
  fetchConfigBootstrap,
  fetchSessionDetail,
  fetchSessions,
  fetchWorkspaceFileChanges,
  fetchWorkspaceFileDiff,
  fetchWorkspaceFilePreview,
  fetchWorkspaceFileTree,
  interruptSession,
  interruptSessionToolCall,
  refreshWorkspaceFileTree,
  runSessionShellCommand,
  sendQueuedFollowUp,
  sendSessionMessage,
  submitSessionQuestionResponse,
  transcribeSttAudio,
  updateSession,
  uploadSavedSessionImages,
} from "../../api";
import { useSidebarStore } from "../../hooks/useSidebar";
import { useSessionStore } from "../../store";
import { DEFAULT_PREFERENCES, usePanelPreferences } from "../workspace/panelPreferences";
import type {
  BootstrapPayload,
  ConfigBootstrapPayload,
  ExpandedSessionInput,
  LiveSession,
  SessionDetailPayload,
  SessionRecord,
  TimelineItem,
  UsagePayload,
} from "../../types";

type SessionTimelineMockProps = {
  items: TimelineItem[];
  itemsVersion: unknown;
  [key: string]: unknown;
};

const usageBarMock = vi.hoisted(() => vi.fn());
const sessionTimelineMock = vi.hoisted(() => vi.fn<(props: SessionTimelineMockProps) => ReactNode>());
const composerFocusMock = vi.hoisted(() => vi.fn());

vi.mock("../../hooks/useLiveSessionEvents", () => ({
  useLiveSessionEvents: vi.fn(),
}));

vi.mock("../terminal/TerminalPanel", () => ({
  TerminalPanel: () => <div>Terminal panel</div>,
}));

/** The workspace next to the chat, once it is open. */
export function findWorkspacePanel(): Promise<HTMLElement> {
  return screen.findByRole("complementary", { name: "Workspace panel" });
}

vi.mock("./RunHistory", () => ({
  RunHistory: ({
    sessionId,
    compactThreshold,
    usage,
  }: {
    sessionId: string;
    compactThreshold: number | null;
    usage: UsagePayload | null;
  }) => {
    // The merged gauge lives inside RunHistory on session routes, so forward
    // the usage props to the same spy the standalone UsageBar mock reports to.
    usageBarMock({ compactThreshold, usage });
    return <div>Run History {sessionId}</div>;
  },
}));

vi.mock("./SessionSidebar", () => ({
  SessionSidebar: ({
    sessions,
    onNewSession,
    onUpdateSession,
  }: {
    sessions: SessionRecord[];
    onNewSession: () => void;
    onUpdateSession: (session: SessionRecord, title: string) => Promise<void>;
  }) => (
    <div>
      <div>Sidebar {sessions.length}</div>
      <button type="button" onClick={onNewSession}>New Session</button>
      <button
        type="button"
        onClick={() => {
          const session = sessions[0];
          if (session) void onUpdateSession(session, "Renamed session");
        }}
      >
        Mock rename session
      </button>
    </div>
  ),
}));

vi.mock("./SessionTimeline", () => ({
  SessionTimeline: (props: SessionTimelineMockProps) => {
    return sessionTimelineMock(props) ?? <div>Timeline {props.items.length}</div>;
  },
}));

vi.mock("./UsageBar", () => ({
  UsageBar: (props: unknown) => {
    usageBarMock(props);
    return <div>Usage Bar</div>;
  },
}));

vi.mock("./DeleteSessionModal", () => ({
  DeleteSessionModal: () => <div>Delete Session Modal</div>,
}));

export function latestSessionTimelineProps(): SessionTimelineMockProps {
  const props: unknown = sessionTimelineMock.mock.calls.at(-1)?.[0];
  if (!props || typeof props !== "object") {
    throw new Error("Expected timeline props to be captured");
  }
  return props as SessionTimelineMockProps;
}

export function latestUsageBarProps(): { compactThreshold: number | null; usage: UsagePayload | null } {
  const props: unknown = usageBarMock.mock.calls.at(-1)?.[0];
  if (!props || typeof props !== "object") {
    throw new Error("Expected usage props to be captured");
  }
  return props as { compactThreshold: number | null; usage: UsagePayload | null };
}

/** The line under the prompt with workspace, panels and run settings. */
export function getStatusLine(): HTMLElement {
  const line = document.querySelector("[data-session-status-line]");
  if (!(line instanceof HTMLElement)) {
    throw new Error("Expected the session status line to be rendered");
  }
  return line;
}

/** The number next to a panel toggle, such as running tasks. */
export function getReadout(toggle: HTMLElement): HTMLElement | null {
  return toggle.querySelector("[data-readout]");
}

export function findRunSettings(): Promise<HTMLElement> {
  return screen.findByRole("button", { name: /^Model profile/ });
}

/** Opens the menu that holds the model profile and the settings of the next turn. */
export async function openRunSettings(user: UserEvent): Promise<HTMLElement> {
  await user.click(await findRunSettings());
  return screen.findByRole("menu");
}

vi.mock("./Composer", async () => {
  const React = await import("react");

  return {
    Composer: React.forwardRef(function MockComposer(
      {
        runSettings,
        supportsImageInputs,
        isSubmitting,
        inputEnabled,
        canCreateSession,
        canQueueFollowUp,
        queuedFollowUps,
        liveSessionId,
        interactiveMode,
        onSubmit,
        dictationAvailable,
        dictationUnavailableReason,
        onTranscribeDictation,
        onEnhancePrompt,
        isEnhancingPrompt,
        canInterrupt,
        isInterrupting,
        onInterrupt,
        restoredInput,
        inputHistory,
      }: {
        runSettings?: React.ReactNode;
        supportsImageInputs: boolean;
        isSubmitting: boolean;
        inputEnabled?: boolean;
        canCreateSession?: boolean;
        canQueueFollowUp?: boolean;
        queuedFollowUps?: { text: string }[];
        liveSessionId?: string | null;
        inputHistory?: string[];
        interactiveMode: boolean;
        onSubmit: (payload: { text: string; files?: File[]; images: File[] }) => Promise<void>;
        dictationAvailable?: boolean;
        dictationUnavailableReason?: string | null;
        onTranscribeDictation?: (file: File) => Promise<string>;
        onEnhancePrompt?: (text: string) => Promise<string>;
        isEnhancingPrompt?: boolean;
        canInterrupt?: boolean;
        isInterrupting?: boolean;
        onInterrupt?: () => void;
        restoredInput?: string | null;
      },
      ref,
    ) {
      React.useImperativeHandle(ref, () => ({
        focus: composerFocusMock,
      }));

      return (
        <div>
          <div data-testid="composer-footer">{runSettings}</div>
          <div>Composer images {String(supportsImageInputs)}</div>
          <div>Composer submitting {String(isSubmitting)}</div>
          <div>Composer input enabled {String(inputEnabled)}</div>
          <div>Composer queue {queuedFollowUps?.map((item) => item.text).join(", ")}</div>
          <div>Composer can queue {String(canQueueFollowUp)}</div>
          <div>Composer can create {String(canCreateSession)}</div>
          <div>Composer live session {liveSessionId ?? ""}</div>
          <div>Composer interactive {String(interactiveMode)}</div>
          <div>Composer dictation available {String(dictationAvailable)}</div>
          <div>Composer dictation reason {dictationUnavailableReason ?? ""}</div>
          <div>Composer enhancing {String(isEnhancingPrompt)}</div>
          <div>Composer restored {restoredInput ?? ""}</div>
          <div>Composer history {JSON.stringify(inputHistory ?? [])}</div>
          {canInterrupt ? (
            <button
              type="button"
              aria-label="Interrupt current run"
              disabled={Boolean(isInterrupting)}
              onClick={() => onInterrupt?.()}
            >
              Stop
            </button>
          ) : null}
          <button
            type="button"
            onClick={() => {
              void onSubmit({
                text: "review @docs",
                images: [new File(["image"], "diagram.png", { type: "image/png" })],
              });
            }}
          >
            Submit Expanded
          </button>
          <button
            type="button"
            onClick={() => {
              void onSubmit({
                text: "/plan",
                files: [new File(["report"], "report.pdf")],
                images: [new File(["image"], "slash-diagram.png", { type: "image/png" })],
              });
            }}
          >
            Submit Slash
          </button>
          <button
            type="button"
            onClick={() => {
              void onSubmit({ text: "/new", images: [] });
            }}
          >
            Submit New Slash
          </button>
          <button type="button" onClick={() => { void onSubmit({ text: "/status", images: [] }); }}>
            Submit Status
          </button>
          <button
            type="button"
            onClick={() => {
              void onSubmit({ text: "!ls -la", images: [] });
            }}
          >
            Submit Shell
          </button>
          <button
            type="button"
            onClick={() => {
              void (async () => {
                if (!onTranscribeDictation) return;
                const text = await onTranscribeDictation(
                  new File(["RIFF"], "dictation.wav", { type: "audio/wav" }),
                );
                document.body.dataset.mockTranscript = text;
              })();
            }}
          >
            Transcribe Dictation
          </button>
          <button
            type="button"
            onClick={() => {
              void (async () => {
                if (!onEnhancePrompt) return;
                const text = await onEnhancePrompt("rough prompt");
                document.body.dataset.mockEnhancedPrompt = text;
              })();
            }}
          >
            Enhance Prompt
          </button>
        </div>
      );
    }),
  };
});

vi.mock("../../api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api")>();
  return {
    ...actual,
    createSession: vi.fn(),
    deleteSession: vi.fn(),
    enhancePrompt: vi.fn(),
    expandSessionInput: vi.fn(),
    fetchBootstrap: vi.fn(),
    fetchConfigBootstrap: vi.fn(),
    fetchLocalSttStatus: vi.fn(),
    fetchSessionDetail: vi.fn(),
    fetchSessions: vi.fn(),
    switchWorkspace: vi.fn(),
    fetchRecentWorkspaces: vi.fn().mockResolvedValue({ picker_available: true, workspaces: [] }),
    fetchGitBranches: vi.fn(),
    fetchGitWorktrees: vi.fn(() => Promise.resolve([])),
    fetchGitHistory: vi.fn(() => Promise.resolve({
      is_repository: true, has_server: false, commits: [], pending: null, undo: null, can_take_back: false, writes_messages: false,
      sync: { branch: null, remote: null, ahead: 0, behind: 0, main: null, main_behind: 0 },
    })),
    fetchWorkspaceFileChanges: vi.fn(),
    fetchWorkspaceFileDiff: vi.fn(),
    fetchWorkspaceFilePreview: vi.fn(),
    fetchWorkspaceFileTree: vi.fn(),
    interruptSession: vi.fn(),
    interruptSessionToolCall: vi.fn(),
    refreshWorkspaceFileTree: vi.fn(),
    runSessionShellCommand: vi.fn(),
  sendQueuedFollowUp: vi.fn(),
    sendSessionMessage: vi.fn(),
  cancelQueuedFollowUp: vi.fn(),
    setActiveModelProfile: vi.fn(),
    setSessionProfile: vi.fn(),
    setLiveSessionProfile: vi.fn(),
    submitSessionQuestionResponse: vi.fn(),
    transcribeSttAudio: vi.fn(),
    updateSession: vi.fn(),
    uploadSavedSessionFiles: vi.fn().mockResolvedValue(["file-1"]),
    uploadSavedSessionImages: vi.fn(),
  };
});

export function makeBootstrap(overrides: Partial<BootstrapPayload> = {}): BootstrapPayload {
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
    ...overrides,
  };
}

export function makeConfigBootstrap(
  overrides: Partial<ConfigBootstrapPayload> = {},
): ConfigBootstrapPayload {
  return {
    config_revision: "rev-1",
    active_profile_id: "analysis",
    stt_provider_id: null,
    prompt_enhancement_profile_id: null,
    commit_message_profile_id: null,
    write_commit_messages: true,
    new_sessions_in_worktree: false,
    suggest_next_prompt: true,
    next_prompt_profile_id: null,
    generate_titles: false,
    title_mode: "local",
    title_profile_id: null,
    maintenance: { retention_days: 30 },
    computer: { full_screen: true, blocked_apps: ["pbi-agent", "1Password"] },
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
        reasoning_summary: null,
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
          provider: "openai",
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
    ],
    commands: [],
    skills: [],
    agents: [],
    options: {
      provider_kinds: ["openai"],
      reasoning_efforts: ["high"],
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
      },
    },
    ...overrides,
  };
}

export function makeLiveSession(overrides: Partial<LiveSession> = {}): LiveSession {
  return {
    live_session_id: "live-1",
    session_id: null,
    task_id: null,
    kind: "session",
    project_dir: "/workspace",
    created_at: "2026-04-16T10:00:00Z",
    status: "running",
    exit_code: null,
    fatal_error: null,
    ended_at: null,
    last_event_seq: 1,
    provider_id: "openai-main",
    profile_id: "analysis",
    provider: "openai",
    model: "gpt-5.4",
    reasoning_effort: "high",
    compact_threshold: 200000,
    ...overrides,
  };
}

export function makeUsage(overrides: Partial<UsagePayload> = {}): UsagePayload {
  return {
    input_tokens: 0,
    cached_input_tokens: 0,
    cache_write_tokens: 0,
    cache_write_1h_tokens: 0,
    output_tokens: 0,
    reasoning_tokens: 0,
    provider_total_tokens: 0,
    sub_agent_input_tokens: 0,
    sub_agent_output_tokens: 0,
    sub_agent_reasoning_tokens: 0,
    sub_agent_provider_total_tokens: 0,
    sub_agent_cost_usd: 0,
    context_tokens: 0,
    total_tokens: 0,
    estimated_cost_usd: 0,
    main_agent_total_tokens: 0,
    sub_agent_total_tokens: 0,
    model: "gpt-5.4",
    service_tier: "default",
    ...overrides,
  };
}

export function makeSessionRecord(overrides: Partial<SessionRecord> = {}): SessionRecord {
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

export function mockSessionDetailWithUsage({
  parentUsage,
  subAgentUsage,
}: {
  parentUsage: UsagePayload;
  subAgentUsage?: UsagePayload | null;
}) {
  vi.mocked(fetchSessionDetail).mockResolvedValue({
    session: makeSessionRecord({ status: "ended", active_run_id: null }),
    status: "ended",
    history_items: [],
    active_live_session: null,
    active_run: null,
    timeline: {
      live_session_id: "live-1",
      session_id: "session-1",
      runtime: {
        provider: "openai",
        provider_id: "openai-main",
        profile_id: "analysis",
        model: "gpt-5.4",
        reasoning_effort: "high",
        compact_threshold: 200000,
      },
      input_enabled: false,
      wait_message: null,
      processing: null,
      session_usage: parentUsage,
      turn_usage: null,
      session_ended: true,
      fatal_error: null,
      pending_user_questions: null,
      queued_follow_ups: [],
      items: [],
      sub_agents: {
        "sub-1": {
          title: "Researcher",
          status: "completed",
          ...(subAgentUsage ? { session_usage: subAgentUsage } : {}),
        },
      },
      last_event_seq: 4,
    },
  } satisfies SessionDetailPayload);
}

export function renderSessionRoute(route: string) {
  return renderWithProviders(
    <AppSidebarLayout>
      <Routes>
        <Route
          path="/sessions"
          element={<SessionPage workspaceRoot="/workspace" workspaceKey="/workspace" supportsImageInputs />}
        />
        <Route
          path="/sessions/:sessionId/sub-agents/:subAgentId"
          element={<SessionPage workspaceRoot="/workspace" workspaceKey="/workspace" supportsImageInputs />}
        />
        <Route
          path="/sessions/:sessionId"
          element={<SessionPage workspaceRoot="/workspace" workspaceKey="/workspace" supportsImageInputs />}
        />
      </Routes>
    </AppSidebarLayout>,
    { route },
  );
}

export function dispatchWindowKeydown(init: KeyboardEventInit) {
  const event = new KeyboardEvent("keydown", {
    bubbles: true,
    cancelable: true,
    ...init,
  });
  let dispatchResult = true;

  act(() => {
    dispatchResult = window.dispatchEvent(event);
  });

  return { event, dispatchResult };
}

export { sessionTimelineMock, composerFocusMock };

/**
 * Without layout everything sits at the same point, so the resizing library
 * would take every click for a drag of its divider. Move that out of the way.
 */
function moveDividersAside() {
  const spy = vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
    return this.hasAttribute("data-separator") ? new DOMRect(-1000, -1000, 8, 8) : new DOMRect();
  });
  return () => spy.mockRestore();
}

function resetWorkspacePanel() {
  usePanelPreferences.setState(DEFAULT_PREFERENCES);
  vi.mocked(fetchWorkspaceFileChanges).mockResolvedValue([]);
  vi.mocked(fetchWorkspaceFileDiff).mockResolvedValue({ path: "", diff: null, error: "not_found" });
}

export function setupSessionPage() {
  let restoreDividers = () => {};
  beforeEach(() => {
    restoreDividers = moveDividersAside();
    sessionTimelineMock.mockReset();
    window.localStorage.clear();
    delete document.body.dataset.mockTranscript;
    useSidebarStore.setState({ isOpen: true });
    resetWorkspacePanel();
    useSessionStore.setState({
      activeSessionKey: null,
      sessionsByKey: {},
      liveSessionIndex: {},
      sessionIndex: {},
    });
    vi.mocked(fetchBootstrap).mockResolvedValue(makeBootstrap());
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(makeConfigBootstrap());
    vi.mocked(fetchSessions).mockResolvedValue([makeSessionRecord()]);
    vi.mocked(createSession).mockResolvedValue(
      makeSessionRecord({ session_id: "fresh-session", title: "" }),
    );
    vi.mocked(enhancePrompt).mockResolvedValue({
      text: "Refined prompt.",
      session: makeSessionRecord({ total_tokens: 42, input_tokens: 30, output_tokens: 12 }),
    });
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord(),
      history_items: [],
      active_live_session: null,
    } satisfies SessionDetailPayload);
    vi.mocked(expandSessionInput).mockResolvedValue({
      text: "review @docs and @images/diagram.png",
      file_paths: ["docs/spec.md"],
      image_paths: ["images/diagram.png", "images/diagram.png"],
      warnings: ["Expanded one mention."],
    } satisfies ExpandedSessionInput);
    vi.mocked(uploadSavedSessionImages).mockResolvedValue([
      {
        upload_id: "saved-upload-1",
        name: "diagram.png",
        mime_type: "image/png",
        byte_count: 5,
        preview_url: "/api/uploads/saved-upload-1",
      },
    ]);
    vi.mocked(sendSessionMessage).mockResolvedValue(
      makeLiveSession({ live_session_id: "live-new", session_id: "session-1", last_event_seq: 3 }),
    );
    vi.mocked(runSessionShellCommand).mockResolvedValue(
      makeLiveSession({ live_session_id: "live-new", session_id: "session-1", last_event_seq: 3 }),
    );
    vi.mocked(sendQueuedFollowUp).mockResolvedValue(
      makeLiveSession({ live_session_id: "live-processing", session_id: "session-1", last_event_seq: 4 }),
    );
    vi.mocked(cancelQueuedFollowUp).mockResolvedValue(
      makeLiveSession({ live_session_id: "live-processing", session_id: "session-1", last_event_seq: 4 }),
    );
    vi.mocked(interruptSession).mockResolvedValue(
      makeLiveSession({ live_session_id: "live-processing", session_id: "session-1" }),
    );
    vi.mocked(interruptSessionToolCall).mockResolvedValue(
      makeLiveSession({ live_session_id: "live-processing", session_id: "session-1" }),
    );
    vi.mocked(submitSessionQuestionResponse).mockResolvedValue(
      makeLiveSession({ live_session_id: "live-question", session_id: "session-1" }),
    );
    vi.mocked(transcribeSttAudio).mockResolvedValue({ text: "dictated request" });
    vi.mocked(updateSession).mockResolvedValue(makeSessionRecord({ title: "Renamed session" }));
    vi.mocked(fetchWorkspaceFileTree).mockResolvedValue({
      items: [
        { path: "src/app.ts", kind: "file" },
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
    });
    vi.mocked(refreshWorkspaceFileTree).mockResolvedValue({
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
    vi.mocked(fetchWorkspaceFilePreview).mockResolvedValue({
      path: "src/app.ts",
      content: "console.log('hello');\n",
      size_bytes: 22,
      truncated: false,
      error: null,
    });
  });

  afterEach(() => {
    restoreDividers();
    vi.clearAllMocks();
    sessionTimelineMock.mockClear();
    composerFocusMock.mockClear();
  });
}
