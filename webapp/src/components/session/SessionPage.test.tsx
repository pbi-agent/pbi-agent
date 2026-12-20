import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { useTerminalStore } from "../terminal/terminalStore";
import { SessionPage } from "./SessionPage";
import { renderWithProviders } from "../../test/render";
import { useLiveSessionEvents } from "../../hooks/useLiveSessionEvents";
import {
  ApiError,
  cancelQueuedFollowUp,
  createSession,
  enhancePrompt,
  expandSessionInput,
  fetchBootstrap,
  fetchConfigBootstrap,
  fetchLocalSttStatus,
  fetchSessionDetail,
  fetchSessions,
  fetchWorkspaceFilePreview,
  fetchWorkspaceFileTree,
  interruptSession,
  interruptSessionToolCall,
  refreshWorkspaceFileTree,
  runSessionShellCommand,
  sendQueuedFollowUp,
  sendSessionMessage,
  setActiveModelProfile,
  setSessionProfile,
  submitSessionQuestionResponse,
  transcribeSttAudio,
  updateSession,
  uploadSavedSessionImages,
} from "../../api";
import { useSidebarStore } from "../../hooks/useSidebar";
import { createEmptySessionState, getSavedSessionKey, useSessionStore } from "../../store";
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

vi.mock("./ConnectionBadge", () => ({
  ConnectionBadge: ({ connection }: { connection: string }) => <div>Connection {connection}</div>,
}));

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

function latestSessionTimelineProps(): SessionTimelineMockProps {
  const props: unknown = sessionTimelineMock.mock.calls.at(-1)?.[0];
  if (!props || typeof props !== "object") {
    throw new Error("Expected timeline props to be captured");
  }
  return props as SessionTimelineMockProps;
}

function latestUsageBarProps(): { compactThreshold: number | null; usage: UsagePayload | null } {
  const props: unknown = usageBarMock.mock.calls.at(-1)?.[0];
  if (!props || typeof props !== "object") {
    throw new Error("Expected usage props to be captured");
  }
  return props as { compactThreshold: number | null; usage: UsagePayload | null };
}

function getSessionTopbar(): HTMLElement {
  const topbar = document.querySelector("[data-session-topbar]");
  if (!(topbar instanceof HTMLElement)) {
    throw new Error("Expected session topbar to be rendered");
  }
  return topbar;
}

function getChangeDot(toggle: HTMLElement): HTMLElement | null {
  return toggle.querySelector("[data-change-dot]");
}

vi.mock("./Composer", async () => {
  const React = await import("react");

  return {
    Composer: React.forwardRef(function MockComposer(
      {
        supportsImageInputs,
        isSubmitting,
        inputEnabled,
        canCreateSession,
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
        supportsImageInputs: boolean;
        isSubmitting: boolean;
        inputEnabled?: boolean;
        canCreateSession?: boolean;
        liveSessionId?: string | null;
        inputHistory?: string[];
        interactiveMode: boolean;
        onSubmit: (payload: { text: string; images: File[] }) => Promise<void>;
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
          <div>Composer images {String(supportsImageInputs)}</div>
          <div>Composer submitting {String(isSubmitting)}</div>
          <div>Composer input enabled {String(inputEnabled)}</div>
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
    uploadSavedSessionImages: vi.fn(),
  };
});

function makeBootstrap(overrides: Partial<BootstrapPayload> = {}): BootstrapPayload {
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

function makeLiveSession(overrides: Partial<LiveSession> = {}): LiveSession {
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

function makeUsage(overrides: Partial<UsagePayload> = {}): UsagePayload {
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

function makeSessionRecord(overrides: Partial<SessionRecord> = {}): SessionRecord {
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

function mockSessionDetailWithUsage({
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

function renderSessionRoute(route: string) {
  return renderWithProviders(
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
    </Routes>,
    { route },
  );
}

function dispatchWindowKeydown(init: KeyboardEventInit) {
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

describe("SessionPage", () => {
  beforeEach(() => {
    sessionTimelineMock.mockReset();
    window.localStorage.clear();
    delete document.body.dataset.mockTranscript;
    useSidebarStore.setState({ isOpen: true });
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

    const topbar = getSessionTopbar();
    const toggle = await within(topbar).findByRole("button", { name: "Open Todo" });
    expect(toggle).toHaveAttribute("data-topbar-control", "todo");
    expect(toggle).toHaveAttribute("aria-keyshortcuts", "Alt+Shift+T");

    expect(getChangeDot(toggle)).toBeInTheDocument();
    await user.click(toggle);

    const panel = await screen.findByRole("complementary", { name: "Todo" });
    expect(await within(panel).findByText("Next item")).toBeInTheDocument();
    expect(getChangeDot(toggle)).toBeInTheDocument();
    expect(fetchWorkspaceFilePreview).toHaveBeenCalledWith("TODO.md");
    expect(within(topbar).getByRole("button", { name: "Close Todo" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    // Opening another side panel replaces the Todo panel, like the other tabs.
    await user.click(within(topbar).getByRole("button", { name: "Open terminal" }));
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
    const header = within(getSessionTopbar());
    expect(await header.findByLabelText("Current branch: feature/chat")).toBeInTheDocument();
    vi.mocked(fetchWorkspaceFileTree).mockResolvedValue({ ...tree, git_repository: true, git_detached_head: "abc1234567" });
    await act(async () => { await queryClient.invalidateQueries({ queryKey: ["workspace-file-tree"] }); });
    expect(await header.findByText("Detached · abc1234")).toBeInTheDocument();
    expect(screen.queryAllByText("feature/chat")).toHaveLength(0);
    vi.mocked(fetchWorkspaceFileTree).mockResolvedValue({ ...tree, git_repository: false });
    await act(async () => { await queryClient.invalidateQueries({ queryKey: ["workspace-file-tree"] }); });
    await waitFor(() => expect(screen.queryAllByText("Detached · abc1234")).toHaveLength(0));
  });

  it("updates the Todo dot on tree refreshes while the explorer stays closed", async () => {
    const setStatus = (status: "M" | "A" | null) => {
      vi.mocked(fetchWorkspaceFileTree).mockResolvedValue({
        items: [
          { path: "README.md", kind: "file", git_status: "M" },
          { path: "TODO.md", kind: "file", git_status: status },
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
    };
    setStatus(null);
    const { queryClient } = renderSessionRoute("/sessions/session-1");
    const toggle = await screen.findByRole("button", { name: "Open Todo" });
    expect(getChangeDot(toggle)).not.toBeInTheDocument();

    for (const status of ["M", "A", null] as const) {
      setStatus(status);
      await act(async () => {
        await queryClient.invalidateQueries({ queryKey: ["workspace-file-tree"] });
      });
      await waitFor(() => expect(getChangeDot(toggle) !== null).toBe(status !== null));
    }
  });

  it("hides the Todo shortcut when the workspace has no TODO.md", async () => {
    renderSessionRoute("/sessions/session-1");

    const topbar = getSessionTopbar();
    await within(topbar).findByRole("button", { name: /workspace explorer/i });
    await waitFor(() => {
      expect(fetchWorkspaceFileTree).toHaveBeenCalled();
    });
    expect(within(topbar).queryByRole("button", { name: "Open Todo" })).not.toBeInTheDocument();
  });

  it("shows the workspace badge in the session topbar when the sidebar is collapsed", async () => {
    act(() => {
      useSidebarStore.setState({ isOpen: false });
    });

    renderSessionRoute("/sessions/session-1");

    const topbar = getSessionTopbar();
    const workspaceLabel = await within(topbar).findByText("workspace/demo");
    const sidebar = screen.getByRole("complementary", { name: "Application sidebar" });

    expect(workspaceLabel.closest("[data-session-topbar-workspace]")).toBeInTheDocument();
    expect(workspaceLabel).toHaveAccessibleName("Switch workspace");
    expect(workspaceLabel.closest('[data-slot="badge"]')).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Expand sidebar" })).toBeInTheDocument();
    expect(within(sidebar).queryByText("workspace/demo")).not.toBeInTheDocument();
  });

  it("shows the session title in the session topbar only when the sidebar is collapsed", async () => {
    renderSessionRoute("/sessions/session-1");

    const topbar = getSessionTopbar();
    await waitFor(() => expect(fetchSessionDetail).toHaveBeenCalled());
    expect(topbar.querySelector("[data-session-topbar-title]")).not.toBeInTheDocument();

    act(() => {
      useSidebarStore.setState({ isOpen: false });
    });

    const title = await within(topbar).findByText("Planning session");
    expect(title).toHaveAttribute("data-session-topbar-title");
    expect(title.closest("[data-session-topbar-workspace]")).toBeInTheDocument();
  });

  it("keeps the topbar title empty until the session record has loaded", async () => {
    act(() => {
      useSidebarStore.setState({ isOpen: false });
    });
    vi.mocked(fetchSessions).mockResolvedValue([]);
    vi.mocked(fetchSessionDetail).mockReturnValue(new Promise<SessionDetailPayload>(() => {}));

    renderSessionRoute("/sessions/session-1");

    const topbar = getSessionTopbar();
    await within(topbar).findByText("workspace/demo");
    expect(topbar.querySelector("[data-session-topbar-title]")).not.toBeInTheDocument();
    expect(within(topbar).queryByText("Untitled session")).not.toBeInTheDocument();
  });

  it("fades in a topbar title that replaces the previous one for the same session", async () => {
    act(() => {
      useSidebarStore.setState({ isOpen: false });
    });
    const { queryClient } = renderSessionRoute("/sessions/session-1");
    const topbar = getSessionTopbar();
    const placeholder = await within(topbar).findByText("Planning session");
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

    const generated = await within(topbar).findByText("Generated title");
    expect(generated).toHaveAttribute("data-text-transition");
  });

  it("does not duplicate the workspace badge in the session topbar when the sidebar is open", async () => {
    renderSessionRoute("/sessions/session-1");

    const topbar = getSessionTopbar();
    const workspaceLabels = await screen.findAllByText("workspace/demo");
    const sidebar = screen.getByRole("complementary", { name: "Application sidebar" });

    expect(workspaceLabels).toHaveLength(1);
    expect(within(sidebar).getByText("workspace/demo")).toBeInTheDocument();
    expect(within(topbar).queryByText("workspace/demo")).not.toBeInTheDocument();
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
    expect(fetchWorkspaceFileTree).toHaveBeenCalledTimes(1);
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
    ["foreground", false],
    ["background", true],
  ] as const)(
    "shows the background tasks dot for a running %s task: %s",
    async (mode, dotShown) => {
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
                status: "running",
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
      expect(getChangeDot(toggle) !== null).toBe(dotShown);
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

  it("shows a workspace explorer shortcut dot for hidden changed files", async () => {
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

    const toggle = await screen.findByRole("button", { name: "Open workspace explorer" });
    await waitFor(() => {
      expect(getChangeDot(toggle)).toBeInTheDocument();
    });

    await user.hover(toggle);
    expect(await screen.findByRole("tooltip")).toHaveTextContent("1 changed file");

    await user.click(toggle);

    const openToggle = await screen.findByRole("button", { name: "Close workspace explorer" });
    expect(getChangeDot(openToggle)).not.toBeInTheDocument();
    expect(
      await screen.findByRole("button", { name: "Show changed files only (1 changed)" }),
    ).toBeInTheDocument();
  });

  it("keeps the workspace explorer shortcut dot hidden without changed files", async () => {
    const user = userEvent.setup();
    renderSessionRoute("/sessions/session-1");

    const toggle = await screen.findByRole("button", { name: "Open workspace explorer" });
    await waitFor(() => {
      expect(fetchWorkspaceFileTree).toHaveBeenCalled();
    });
    expect(getChangeDot(toggle)).not.toBeInTheDocument();

    await user.hover(toggle);
    const tooltip = await screen.findByRole("tooltip");
    expect(tooltip).toHaveTextContent("Show workspace files");
    expect(tooltip).not.toHaveTextContent("changed file");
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
      items.map((item) => <TimelineEntry key={item.itemId} item={item} />),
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
      items.map((item) => <TimelineEntry key={item.itemId} item={item} />),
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
    expect(scrollIntoView.mock.contexts.at(-1)).toHaveProperty("textContent", "Scope line");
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

  it("passes only non-empty main-session user messages to the composer history", async () => {
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "running", active_run_id: "live-history" }),
      history_items: [],
      active_live_session: makeLiveSession({ live_session_id: "live-history", session_id: "session-1" }),
      active_run: null,
      timeline: {
        live_session_id: "live-history",
        session_id: "session-1",
        runtime: null,
        input_enabled: true,
        wait_message: null,
        processing: null,
        session_usage: null,
        turn_usage: null,
        session_ended: false,
        fatal_error: null,
        pending_user_questions: null,
      queued_follow_ups: [],
        items: [
          {
            kind: "message",
            itemId: "main-user-1",
            role: "user",
            content: "first request",
            markdown: false,
          },
          {
            kind: "message",
            itemId: "assistant-1",
            role: "assistant",
            content: "answer",
            markdown: true,
          },
          {
            kind: "message",
            itemId: "sub-user-1",
            role: "user",
            content: "sub-agent request",
            markdown: false,
            subAgentId: "sub-1",
          },
          {
            kind: "message",
            itemId: "empty-user",
            role: "user",
            content: "   ",
            markdown: false,
          },
          {
            kind: "message",
            itemId: "main-user-2",
            role: "user",
            content: "!pwd",
            markdown: false,
          },
        ],
        sub_agents: { "sub-1": { title: "Researcher", status: "completed" } },
        last_event_seq: 5,
      },
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");

    expect(
      await screen.findByText('Composer history ["first request","!pwd"]'),
    ).toBeInTheDocument();
  });

  it("passes available dictation when the selected STT provider is credentialed", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(makeConfigBootstrap({
      stt_provider_id: "openai-main",
    }));

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Composer dictation available true")).toBeInTheDocument();
    expect(screen.getByText("Composer dictation reason")).toHaveTextContent(
      "Composer dictation reason",
    );

    await user.click(screen.getByRole("button", { name: "Transcribe Dictation" }));

    await waitFor(() => {
      expect(transcribeSttAudio).toHaveBeenCalledWith(
        expect.objectContaining({ name: "dictation.wav", type: "audio/wav" }),
      );
    });
    expect(document.body.dataset.mockTranscript).toBe("dictated request");
  });

  it("uses provider-level STT support for connected X account dictation readiness", async () => {
    const defaultConfig = makeConfigBootstrap();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(makeConfigBootstrap({
      stt_provider_id: "xai-account",
      providers: [
        {
          id: "xai-account",
          name: "X Account",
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
            backend: "xai_account",
            session_status: "connected",
            has_session: true,
            can_refresh: true,
            account_id: "acct-x",
            email: "x@example.com",
            plan_type: null,
            expires_at: null,
          },
        },
      ],
      options: {
        ...defaultConfig.options,
        provider_kinds: ["xai"],
        provider_metadata: {
          xai: {
            label: "xAI",
            description: "Uses xAI.",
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
            default_model: "grok-4",
            default_sub_agent_model: null,
            default_responses_url: null,
            default_generic_api_url: null,
            supports_responses_url: false,
            supports_generic_api_url: false,
            supports_service_tier: false,
            supports_image_inputs: true,
            supports_model_profiles: true,
            supports_stt: true,
          },
        },
      },
    }));

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Composer dictation available false")).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText(/Composer dictation reason/)).toHaveTextContent(
        "X Account does not support speech-to-text. Choose another provider in Settings.",
      );
    });
  });

  it("enables dictation with the on-device model only once it is installed", async () => {
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({ stt_provider_id: "@local" }),
    );
    vi.mocked(fetchLocalSttStatus).mockResolvedValue({
      state: "downloading",
      downloaded_bytes: 257_500_000,
      total_bytes: 515_000_000,
      error: null,
    });

    const view = renderSessionRoute("/sessions/session-1");

    await waitFor(() => {
      expect(screen.getByText(/Composer dictation reason/)).toHaveTextContent(
        "The on-device speech model is downloading (50%).",
      );
    });
    expect(screen.getByText("Composer dictation available false")).toBeInTheDocument();
    view.unmount();

    vi.mocked(fetchLocalSttStatus).mockResolvedValue({
      state: "ready",
      downloaded_bytes: 515_000_000,
      total_bytes: 515_000_000,
      error: null,
    });
    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Composer dictation available true")).toBeInTheDocument();
  });

  it("passes a Settings reason when no STT provider is selected", async () => {
    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Composer dictation available false")).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText(/Composer dictation reason/)).toHaveTextContent(
        "Choose a speech-to-text provider in Settings to use dictation.",
      );
    });
  });

  it("enhances a draft with the current saved session without submitting it", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchSessionDetail)
      .mockResolvedValueOnce({
        session: makeSessionRecord(),
        history_items: [],
        active_live_session: null,
      } satisfies SessionDetailPayload)
      .mockResolvedValue({
        session: makeSessionRecord({ total_tokens: 42, input_tokens: 30, output_tokens: 12 }),
        history_items: [],
        active_live_session: null,
      } satisfies SessionDetailPayload);
    const { queryClient } = renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Timeline 0")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Enhance Prompt" }));

    await waitFor(() => {
      expect(enhancePrompt).toHaveBeenCalledWith({
        text: "rough prompt",
        session_id: "session-1",
      });
    });
    expect(document.body.dataset.mockEnhancedPrompt).toBe("Refined prompt.");
    expect(sendSessionMessage).not.toHaveBeenCalled();
    expect(runSessionShellCommand).not.toHaveBeenCalled();
    await waitFor(() => {
      const detail = queryClient.getQueryData<SessionDetailPayload>([
        "session",
        "session-1",
      ]);
      expect(detail?.session.total_tokens).toBe(42);
    });
  });

  it("enhances an unsaved draft without creating a session id", async () => {
    const user = userEvent.setup();
    renderSessionRoute("/sessions");

    expect(await screen.findByText("Composer can create true")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Enhance Prompt" }));

    await waitFor(() => {
      expect(enhancePrompt).toHaveBeenCalledWith({
        text: "rough prompt",
        session_id: null,
      });
    });
    expect(sendSessionMessage).not.toHaveBeenCalled();
    expect(runSessionShellCommand).not.toHaveBeenCalled();
    expect(document.body.dataset.mockEnhancedPrompt).toBe("Refined prompt.");
  });

  it("passes a Settings credentials reason when the selected STT provider has no credentials", async () => {
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(makeConfigBootstrap({
      stt_provider_id: "openai-main",
      providers: [
        {
          ...makeConfigBootstrap().providers[0],
          has_secret: false,
          supports_stt: true,
        },
      ],
    }));

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Composer dictation available false")).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText(/Composer dictation reason/)).toHaveTextContent(
        "Add credentials for OpenAI Main in Settings to use dictation.",
      );
    });
  });

  it("uses the sandbox workspace label in the collapsed session topbar badge", async () => {
    const user = userEvent.setup();
    act(() => {
      useSidebarStore.setState({ isOpen: false });
    });
    vi.mocked(fetchBootstrap).mockResolvedValue({
      ...makeBootstrap(),
      workspace_root: "/workspace/d0918d973e2e241d",
      workspace_key: "/Users/ada/project",
      workspace_display_path: "/Users/ada/project",
      is_sandbox: true,
    });

    renderSessionRoute("/sessions/session-1");

    const topbar = getSessionTopbar();
    const workspaceLabel = await within(topbar).findByText("Sandbox · ada/project");
    expect(within(topbar).queryByText("workspace/d0918d973e2e241d")).not.toBeInTheDocument();

    const workspaceBadge = workspaceLabel;
    expect(workspaceBadge).toHaveAccessibleName("Switch workspace");
    expect(workspaceBadge).toHaveClass("min-w-0", "truncate");
    await user.hover(workspaceBadge);
    expect(await screen.findByRole("tooltip")).toHaveTextContent("/Users/ada/project");
  });

  it("uses the shared app tooltip for the interactive mode toggle", async () => {
    const user = userEvent.setup();
    window.localStorage.setItem("pbi-agent.interactive-mode", "false");
    renderSessionRoute("/sessions/session-1");

    const toggle = await screen.findByRole("button", {
      name: "Enable interactive mode",
    });
    expect(toggle).not.toHaveAttribute("title");
    expect(toggle).toHaveAttribute("data-topbar-control", "interactive");
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    expect(screen.queryByText("Interactive")).not.toBeInTheDocument();

    await user.hover(toggle);

    const tooltip = await screen.findByRole("tooltip");
    expect(tooltip).toHaveTextContent(
      "Interactive mode off. Let the agent create forms, charts and tables tailored to your conversation. Shift+Tab to enable.",
    );
    expect(tooltip.closest("[data-app-tooltip]")).not.toBeNull();

    await user.click(toggle);

    const enabledToggle = await screen.findByRole("button", { name: "Disable interactive mode" });
    expect(enabledToggle).toHaveAttribute("aria-pressed", "true");
    expect(enabledToggle).toHaveAttribute("data-topbar-control", "interactive");

    await user.unhover(toggle);
    await user.hover(enabledToggle);
    expect(await screen.findByRole("tooltip")).toHaveTextContent(
      "Interactive mode on. The agent can create forms, charts and tables tailored to your conversation. Shift+Tab to disable.",
    );
  });

  it("remembers interactive mode across remounts after clicks and Shift+Tab", async () => {
    const user = userEvent.setup();
    const key = "pbi-agent.interactive-mode";
    window.localStorage.setItem(key, "true");
    const first = renderSessionRoute("/sessions/session-1");
    const toggle = await screen.findByRole("button", { name: "Disable interactive mode" });
    expect(toggle).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("Composer interactive true")).toBeInTheDocument();
    await user.click(toggle);
    expect(window.localStorage.getItem(key)).toBe("false");
    first.unmount();

    const second = renderSessionRoute("/sessions/session-1");
    expect(await screen.findByRole("button", { name: "Enable interactive mode" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );
    expect(screen.getByText("Composer interactive false")).toBeInTheDocument();
    const { event, dispatchResult } = dispatchWindowKeydown({ key: "Tab", shiftKey: true });
    expect(event.defaultPrevented).toBe(true);
    expect(dispatchResult).toBe(false);
    expect(window.localStorage.getItem(key)).toBe("true");
    second.unmount();

    renderSessionRoute("/sessions/session-1");
    expect(await screen.findByRole("button", { name: "Disable interactive mode" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByText("Composer interactive true")).toBeInTheDocument();
  });

  it("ignores non-matching interactive mode shortcut variants", async () => {
    window.localStorage.setItem("pbi-agent.interactive-mode", "false");
    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByRole("button", { name: "Enable interactive mode" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );

    const ignoredShortcuts: KeyboardEventInit[] = [
      { key: "Tab" },
      { key: "Tab", shiftKey: true, repeat: true },
      { key: "Tab", shiftKey: true, ctrlKey: true },
      { key: "Tab", shiftKey: true, altKey: true },
      { key: "Tab", shiftKey: true, metaKey: true },
    ];

    for (const shortcut of ignoredShortcuts) {
      const { event, dispatchResult } = dispatchWindowKeydown(shortcut);
      expect(event.defaultPrevented).toBe(false);
      expect(dispatchResult).toBe(true);
      expect(screen.getByRole("button", { name: "Enable interactive mode" })).toHaveAttribute(
        "aria-pressed",
        "false",
      );
      expect(screen.getByText("Composer interactive false")).toBeInTheDocument();
    }
  });

  it("toggles tool history with Alt+Shift+H on main session routes", async () => {
    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByRole("button", { name: "Enable tool history" })).toHaveAttribute(
      "aria-keyshortcuts",
      "Alt+Shift+H",
    );

    const firstShortcut = dispatchWindowKeydown({
      key: "h",
      code: "KeyH",
      altKey: true,
      shiftKey: true,
    });

    expect(firstShortcut.event.defaultPrevented).toBe(true);
    expect(firstShortcut.dispatchResult).toBe(false);
    expect(await screen.findByRole("button", { name: "Disable tool history" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await waitFor(() => {
      expect(window.localStorage.getItem("pbi-agent.include-tool-history")).toBe("true");
    });

    const secondShortcut = dispatchWindowKeydown({
      key: "h",
      code: "KeyH",
      altKey: true,
      shiftKey: true,
    });

    expect(secondShortcut.event.defaultPrevented).toBe(true);
    expect(secondShortcut.dispatchResult).toBe(false);
    expect(await screen.findByRole("button", { name: "Enable tool history" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );
    await waitFor(() => {
      expect(window.localStorage.getItem("pbi-agent.include-tool-history")).toBe("false");
    });
  });

  it("ignores non-matching tool history shortcut variants", async () => {
    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByRole("button", { name: "Enable tool history" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );

    const ignoredShortcuts: KeyboardEventInit[] = [
      { key: "h", altKey: true },
      { key: "h", shiftKey: true },
      { key: "h", altKey: true, shiftKey: true, repeat: true },
      { key: "h", altKey: true, shiftKey: true, ctrlKey: true },
      { key: "h", altKey: true, shiftKey: true, metaKey: true },
    ];

    for (const shortcut of ignoredShortcuts) {
      const { event, dispatchResult } = dispatchWindowKeydown(shortcut);
      expect(event.defaultPrevented).toBe(false);
      expect(dispatchResult).toBe(true);
      expect(screen.getByRole("button", { name: "Enable tool history" })).toHaveAttribute(
        "aria-pressed",
        "false",
      );
      expect(window.localStorage.getItem("pbi-agent.include-tool-history")).toBe("false");
    }
  });

  it("renders sub-agent routes as hidden read-only child sessions", async () => {
    useSessionStore.setState((state) => ({
      ...state,
      sessionIndex: { "session-1": getSavedSessionKey("session-1") },
      sessionsByKey: {
        [getSavedSessionKey("session-1")]: {
          ...createEmptySessionState(),
          key: getSavedSessionKey("session-1"),
          sessionId: "session-1",
          connection: "connected",
          items: [
            {
              kind: "message",
              itemId: "parent-msg",
              role: "assistant",
              content: "Parent only",
              markdown: true,
            },
            {
              kind: "message",
              itemId: "sub-msg",
              role: "assistant",
              content: "Sub-agent only",
              markdown: true,
              subAgentId: "sub-1",
            },
          ],
          subAgents: { "sub-1": { title: "Researcher", status: "completed" } },
          itemsVersion: 1,
        },
      },
    }));

    renderSessionRoute("/sessions/session-1/sub-agents/sub-1");

    await screen.findByText("Timeline 1");
    const onInterruptShellTool = latestSessionTimelineProps()
      .onInterruptShellTool;
    expect(onInterruptShellTool).toEqual(expect.any(Function));
    act(() => {
      (onInterruptShellTool as (callId: string) => void)("call-child-shell");
    });
    await waitFor(() => {
      expect(interruptSessionToolCall).toHaveBeenCalledWith(
        "session-1",
        "call-child-shell",
        "sub-1",
      );
    });
    expect(screen.queryByText("Composer images true")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /interactive mode/i })).not.toBeInTheDocument();
    const { event, dispatchResult } = dispatchWindowKeydown({ key: "Tab", shiftKey: true });
    expect(event.defaultPrevented).toBe(false);
    expect(dispatchResult).toBe(true);
    const toolHistoryShortcut = dispatchWindowKeydown({
      key: "h",
      code: "KeyH",
      altKey: true,
      shiftKey: true,
    });
    expect(toolHistoryShortcut.event.defaultPrevented).toBe(false);
    expect(toolHistoryShortcut.dispatchResult).toBe(true);
    expect(screen.queryByRole("button", { name: /interactive mode/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /tool history/i })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to main session" })).toHaveAttribute(
      "href",
      "/sessions/session-1",
    );
  });

  it("shows parent context usage on the main session route", async () => {
    const parentUsage = makeUsage({ context_tokens: 120000 });
    const subAgentUsage = makeUsage({ context_tokens: 5000 });
    mockSessionDetailWithUsage({ parentUsage, subAgentUsage });

    renderSessionRoute("/sessions/session-1");

    await waitFor(() => {
      expect(latestUsageBarProps().usage).toEqual(parentUsage);
    });
  });

  it("shows selected sub-agent context usage on sub-agent routes", async () => {
    const parentUsage = makeUsage({ context_tokens: 120000 });
    const subAgentUsage = makeUsage({ context_tokens: 5000 });
    mockSessionDetailWithUsage({ parentUsage, subAgentUsage });

    renderSessionRoute("/sessions/session-1/sub-agents/sub-1");

    await waitFor(() => {
      expect(latestUsageBarProps().usage).toEqual(subAgentUsage);
    });
  });

  it("does not fall back to parent context usage on sub-agent routes", async () => {
    const parentUsage = makeUsage({ context_tokens: 120000 });
    mockSessionDetailWithUsage({ parentUsage, subAgentUsage: null });

    renderSessionRoute("/sessions/session-1/sub-agents/sub-1");

    await waitFor(() => {
      expect(latestUsageBarProps()).toEqual(expect.objectContaining({
        compactThreshold: 200000,
        usage: null,
      }));
    });
  });

  it("does not show parent processing as child sub-agent activity", async () => {
    useSessionStore.setState((state) => ({
      ...state,
      sessionIndex: { "session-1": getSavedSessionKey("session-1") },
      sessionsByKey: {
        [getSavedSessionKey("session-1")]: {
          ...createEmptySessionState(),
          key: getSavedSessionKey("session-1"),
          sessionId: "session-1",
          connection: "connected",
          waitMessage: "Parent is still working",
          processing: { active: true, phase: "model_wait", message: "Working" },
          items: [
            {
              kind: "message",
              itemId: "sub-msg",
              role: "assistant",
              content: "Sub-agent done",
              markdown: true,
              subAgentId: "sub-1",
            },
          ],
          subAgents: { "sub-1": { title: "Researcher", status: "completed" } },
          itemsVersion: 1,
        },
      },
    }));

    renderSessionRoute("/sessions/session-1/sub-agents/sub-1");

    await screen.findByText("Timeline 1");
    await waitFor(() => {
      expect(sessionTimelineMock).toHaveBeenLastCalledWith(expect.objectContaining({
        processing: null,
        waitMessage: null,
      }));
    });
  });

  it("does not show an empty working block after a running sub-agent has produced its final response", async () => {
    useSessionStore.setState((state) => ({
      ...state,
      sessionIndex: { "session-1": getSavedSessionKey("session-1") },
      sessionsByKey: {
        [getSavedSessionKey("session-1")]: {
          ...createEmptySessionState(),
          key: getSavedSessionKey("session-1"),
          sessionId: "session-1",
          connection: "connected",
          waitMessage: "Parent is still working",
          processing: { active: true, phase: "tool_execution", message: "Working" },
          items: [
            {
              kind: "message",
              itemId: "sub-user-msg",
              role: "user",
              content: "Delegated task",
              markdown: true,
              subAgentId: "sub-1",
            },
            {
              kind: "message",
              itemId: "sub-final-msg",
              role: "assistant",
              content: "Sub-agent done",
              markdown: true,
              subAgentId: "sub-1",
            },
          ],
          subAgents: { "sub-1": { title: "Researcher", status: "running" } },
          itemsVersion: 1,
        },
      },
    }));

    renderSessionRoute("/sessions/session-1/sub-agents/sub-1");

    await screen.findByText("Timeline 2");
    await waitFor(() => {
      expect(sessionTimelineMock).toHaveBeenLastCalledWith(expect.objectContaining({
        processing: null,
        waitMessage: null,
      }));
    });
  });

  it("hydrates reopened sub-agent routes with persisted user and assistant messages", async () => {
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord(),
      status: "ended",
      history_items: [
        {
          item_id: "msg-parent-user",
          message_id: "msg-parent-user",
          role: "user",
          content: "Parent task",
          markdown: true,
          part_ids: { content: "part-parent-user", file_paths: [], image_attachments: [] },
          file_paths: [],
          image_attachments: [],
          historical: true,
          created_at: "2026-05-09T00:00:00Z",
        },
        {
          item_id: "msg-parent-assistant",
          message_id: "msg-parent-assistant",
          role: "assistant",
          content: "Parent answer",
          markdown: true,
          part_ids: { content: "part-parent-assistant", file_paths: [], image_attachments: [] },
          file_paths: [],
          image_attachments: [],
          historical: true,
          created_at: "2026-05-09T00:00:03Z",
        },
      ],
      active_live_session: null,
      timeline: {
        live_session_id: "run-1",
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
        session_usage: null,
        turn_usage: null,
        session_ended: true,
        fatal_error: null,
        pending_user_questions: null,
      queued_follow_ups: [],
        items: [
          {
            kind: "message",
            itemId: "run-1:subagent-25-message-1",
            role: "user",
            content: "Delegated task",
            markdown: false,
            historical: true,
            sub_agent_id: "run-1:subagent-25",
          },
          {
            kind: "tool_group",
            itemId: "run-1:subagent-25-tool-group-2",
            label: "read_media",
            items: [{ text: "read_media" }],
            status: "completed",
            sub_agent_id: "run-1:subagent-25",
          },
          {
            kind: "message",
            itemId: "run-1:subagent-25-message-3",
            role: "assistant",
            content: "Delegated answer",
            markdown: true,
            historical: true,
            sub_agent_id: "run-1:subagent-25",
          },
        ],
        sub_agents: {
          "run-1:subagent-25": { title: "worker", status: "completed" },
        },
        last_event_seq: 3,
      },
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1/sub-agents/run-1%3Asubagent-25");

    await waitFor(() => {
      const props = latestSessionTimelineProps();
      expect(props.items).toEqual(expect.arrayContaining([
        expect.objectContaining({
          kind: "message",
          itemId: "run-1:subagent-25-message-1",
          content: "Delegated task",
        }),
        expect.objectContaining({
          kind: "tool_group",
          itemId: "run-1:subagent-25-tool-group-2",
        }),
        expect.objectContaining({
          kind: "message",
          itemId: "run-1:subagent-25-message-3",
          content: "Delegated answer",
        }),
      ]));
    });
  });

  it("passes collision-free timeline signatures to timeline rendering", async () => {
    const sessionKey = getSavedSessionKey("session-1");
    vi.mocked(fetchSessionDetail).mockReturnValue(new Promise<SessionDetailPayload>(() => {}));
    useSessionStore.setState((state) => ({
      ...state,
      sessionIndex: { "session-1": sessionKey },
      sessionsByKey: {
        ...state.sessionsByKey,
        [sessionKey]: {
          ...createEmptySessionState(),
          key: sessionKey,
          sessionId: "session-1",
          connection: "connected",
          items: [
            {
              kind: "message",
              itemId: "assistant-msg",
              role: "assistant",
              content: "FB",
              markdown: true,
            },
          ],
          itemsVersion: 1,
        },
      },
    }));

    renderSessionRoute("/sessions/session-1");

    await waitFor(() => {
      const props = latestSessionTimelineProps();
      expect(props.items).toEqual([expect.objectContaining({ content: "FB" })]);
      expect(props.itemsVersion).toEqual(expect.stringContaining("FB"));
    });
    const firstProps = latestSessionTimelineProps();

    act(() => {
      useSessionStore.setState((state) => {
        const current = state.sessionsByKey[sessionKey];
        if (!current) return state;
        return {
          ...state,
          sessionsByKey: {
            ...state.sessionsByKey,
            [sessionKey]: {
              ...current,
              items: [
                {
                  kind: "message",
                  itemId: "assistant-msg",
                  role: "assistant",
                  content: "Ea",
                  markdown: true,
                },
              ],
              itemsVersion: current.itemsVersion + 1,
            },
          },
        };
      });
    });

    await waitFor(() => {
      const props = latestSessionTimelineProps();
      expect(props.items).toEqual([expect.objectContaining({ content: "Ea" })]);
      expect(props.itemsVersion).toEqual(expect.stringContaining("Ea"));
    });
    const secondProps = latestSessionTimelineProps();
    expect(secondProps.itemsVersion).not.toBe(firstProps.itemsVersion);
  });

  afterEach(() => {
    vi.clearAllMocks();
    sessionTimelineMock.mockClear();
    composerFocusMock.mockClear();
  });

  it.each([
    { saved: null, enabled: true },
    { saved: "false", enabled: false },
  ])("sends the first message with interactive mode $enabled when saved value is $saved", async ({ saved, enabled }) => {
    const user = userEvent.setup();
    if (saved !== null) window.localStorage.setItem("pbi-agent.interactive-mode", saved);
    renderSessionRoute("/sessions");

    const name = enabled ? "Disable interactive mode" : "Enable interactive mode";
    expect(await screen.findByRole("button", { name })).toHaveAttribute("aria-pressed", String(enabled));
    expect(screen.getByText(`Composer interactive ${enabled}`)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Submit Expanded" }));

    await waitFor(() => expect(sendSessionMessage).toHaveBeenCalledTimes(1));
    expect(vi.mocked(createSession).mock.calls[0]?.[0]).not.toHaveProperty("interactive_mode");
    expect(sendSessionMessage).toHaveBeenCalledWith(
      "fresh-session",
      expect.objectContaining({ interactive_mode: enabled }),
    );
  });

  it("attaches a new run and uploads images through saved-session continuation", async () => {
    const user = userEvent.setup();

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Timeline 0")).toBeInTheDocument();

    expect(screen.getByRole("button", { name: "Disable interactive mode" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    await user.click(screen.getByRole("button", { name: "Submit Expanded" }));

    await waitFor(() => expect(sendSessionMessage).toHaveBeenCalledTimes(1));
    expect(uploadSavedSessionImages).toHaveBeenCalledWith(
      "session-1",
      expect.arrayContaining([expect.any(File)]),
    );
    expect(sendSessionMessage).toHaveBeenCalledWith("session-1", {
      text: "review @docs and @images/diagram.png",
      file_paths: ["docs/spec.md"],
      image_paths: ["images/diagram.png"],
      image_upload_ids: ["saved-upload-1"],
      profile_id: "analysis",
      interactive_mode: true,
      include_tool_history: false,
      follow_up_delivery: null,
    });
    await waitFor(() => {
      const state = useSessionStore.getState().sessionsByKey[getSavedSessionKey("session-1")];
      expect(state?.liveSessionId).toBe("live-new");
      expect(state?.lastEventSeq).toBe(0);
    });
  });

  it("submits slash commands directly without mention expansion", async () => {
    const user = userEvent.setup();

    window.localStorage.setItem("pbi-agent.interactive-mode", "false");
    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Timeline 0")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Submit Slash" }));

    await waitFor(() => expect(sendSessionMessage).toHaveBeenCalledTimes(1));
    expect(expandSessionInput).not.toHaveBeenCalled();
    expect(uploadSavedSessionImages).toHaveBeenCalledWith(
      "session-1",
      expect.arrayContaining([expect.any(File)]),
    );
    expect(sendSessionMessage).toHaveBeenCalledWith("session-1", {
      text: "/plan",
      file_paths: [],
      image_paths: [],
      image_upload_ids: ["saved-upload-1"],
      profile_id: "analysis",
      interactive_mode: false,
      include_tool_history: false,
      follow_up_delivery: null,
    });
  });

  it("opens the status report locally without sending input to the model", async () => {
    const user = userEvent.setup();
    renderSessionRoute("/sessions/session-1");
    await screen.findByText("Timeline 0");
    await user.click(screen.getByRole("button", { name: "Submit Status" }));
    expect(await screen.findByRole("dialog", { name: "Session status" })).toBeInTheDocument();
    expect(sendSessionMessage).not.toHaveBeenCalled();
    expect(expandSessionInput).not.toHaveBeenCalled();
    expect(createSession).not.toHaveBeenCalled();
    expect(uploadSavedSessionImages).not.toHaveBeenCalled();
  });

  it("shows status for a draft without creating a session", async () => {
    const user = userEvent.setup();
    renderSessionRoute("/sessions");
    await screen.findByRole("button", { name: "Submit Status" });
    await user.click(screen.getByRole("button", { name: "Submit Status" }));
    expect(await screen.findByRole("dialog", { name: "Session status" })).toBeInTheDocument();
    expect(createSession).not.toHaveBeenCalled();
    expect(sendSessionMessage).not.toHaveBeenCalled();
  });

  it("starts and redirects to a fresh session for the new slash command", async () => {
    const user = userEvent.setup();

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Timeline 0")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Submit New Slash" }));

    await waitFor(() => expect(createSession).toHaveBeenCalledTimes(1));
    expect(vi.mocked(createSession).mock.calls[0]?.[0]).toEqual({
      profile_id: "analysis",
    });
    expect(sendSessionMessage).not.toHaveBeenCalled();
    expect(expandSessionInput).not.toHaveBeenCalled();
    await waitFor(() =>
      expect(fetchSessionDetail).toHaveBeenCalledWith("fresh-session")
    );
  });

  it("persists and sends the include tool history preference", async () => {
    const user = userEvent.setup();

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Timeline 0")).toBeInTheDocument();
    const toggle = screen.getByRole("button", { name: "Enable tool history" });
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    expect(toggle).toHaveAttribute("data-topbar-control", "tool-history");

    await user.click(toggle);
    const enabledToggle = await screen.findByRole("button", { name: "Disable tool history" });
    expect(enabledToggle).toHaveAttribute("aria-pressed", "true");
    expect(enabledToggle).toHaveAttribute("data-topbar-control", "tool-history");
    expect(window.localStorage.getItem("pbi-agent.include-tool-history")).toBe("true");
    await user.click(screen.getByRole("button", { name: "Submit Slash" }));

    await waitFor(() => expect(sendSessionMessage).toHaveBeenCalledTimes(1));
    expect(sendSessionMessage).toHaveBeenCalledWith(
      "session-1",
      expect.objectContaining({ interactive_mode: true, include_tool_history: true }),
    );
  });

  it("submits bang-prefixed input through the shell-command endpoint", async () => {
    const user = userEvent.setup();

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Timeline 0")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Submit Shell" }));

    await waitFor(() => expect(runSessionShellCommand).toHaveBeenCalledTimes(1));
    expect(runSessionShellCommand).toHaveBeenCalledWith("session-1", { command: "ls -la" });
    expect(sendSessionMessage).not.toHaveBeenCalled();
    expect(expandSessionInput).not.toHaveBeenCalled();
    await waitFor(() => {
      const state = useSessionStore.getState().sessionsByKey[getSavedSessionKey("session-1")];
      expect(state?.liveSessionId).toBe("live-new");
    });
  });

  it("keeps the composer enabled for lazy-created sessions", async () => {
    renderSessionRoute("/sessions");

    expect(await screen.findByText("Composer can create true")).toBeInTheDocument();
    expect(screen.getByText("Composer input enabled true")).toBeInTheDocument();
    expect(screen.getByText("Connection ready")).toBeInTheDocument();
    expect(screen.getByText("Composer live session")).toBeInTheDocument();
    await waitFor(() => expect(composerFocusMock).toHaveBeenCalled());
  });

  it("shows recovery states instead of masking them as ready", async () => {
    const sessionKey = getSavedSessionKey("session-1");
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "running", active_run_id: "live-recovery" }),
      history_items: [],
      active_live_session: makeLiveSession({
        live_session_id: "live-recovery",
        session_id: "session-1",
      }),
      timeline: {
        live_session_id: "live-recovery",
        session_id: "session-1",
        runtime: null,
        input_enabled: false,
        wait_message: null,
        processing: null,
        session_usage: null,
        turn_usage: null,
        session_ended: false,
        fatal_error: null,
        pending_user_questions: null,
        items: [],
        sub_agents: {},
        last_event_seq: 3,
      },
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Composer live session live-recovery")).toBeInTheDocument();
    const layout = document.querySelector("[data-session-panel-wrapper]");
    expect(layout).toHaveAttribute("data-debug-session-key", sessionKey);
    expect(layout).toHaveAttribute("data-debug-session-id", "session-1");
    expect(layout).toHaveAttribute("data-debug-live-session-id", "live-recovery");
    expect(layout).toHaveAttribute("data-debug-event-cursor", "3");
    expect(layout).toHaveAttribute("data-debug-connection", "disconnected");
    act(() => {
      useSessionStore.getState().setConnection(sessionKey, "recovering");
    });

    await waitFor(() => {
      expect(screen.getByText("Connection recovering")).toBeInTheDocument();
    });
    expect(layout).toHaveAttribute("data-debug-connection", "recovering");
    expect(screen.getByText("Recovering the session from the latest snapshot...")).toBeInTheDocument();

    act(() => {
      useSessionStore.getState().setConnection(sessionKey, "recovery_failed");
    });

    expect(screen.getByText("Connection recovery_failed")).toBeInTheDocument();
    expect(screen.getByText(
      "Unable to recover the live stream. Refresh the session to reload the latest snapshot.",
    )).toBeInTheDocument();
  });

  it("keeps completed saved sessions sendable without an active live run", async () => {
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "ended", active_run_id: null }),
      history_items: [
        {
          item_id: "history-1",
          message_id: "msg-1",
          part_ids: { content: "msg-1:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "done",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-04-16T12:00:00Z",
        },
      ],
      active_live_session: null,
      active_run: null,
      timeline: null,
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Composer can create true")).toBeInTheDocument();
    expect(screen.getByText("Composer input enabled true")).toBeInTheDocument();
    expect(screen.getByText("Composer live session")).toBeInTheDocument();
    expect(screen.getByText("Connection ready")).toBeInTheDocument();
  });

  it("detaches a stale saved-session live id when refresh has no live source", async () => {
    const user = userEvent.setup();
    const sessionKey = getSavedSessionKey("session-1");
    useSessionStore.setState({
      activeSessionKey: sessionKey,
      sessionsByKey: {
        [sessionKey]: {
          ...createEmptySessionState("session-1"),
          liveSessionId: "stale-live",
          connection: "connected",
          items: [
            {
              kind: "message",
              itemId: "stale-message",
              role: "assistant",
              content: "stale local message",
              markdown: true,
            },
          ],
          itemsVersion: 1,
          lastEventSeq: 8,
        },
      },
      liveSessionIndex: { "stale-live": sessionKey },
      sessionIndex: { "session-1": sessionKey },
    });
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "ended", active_run_id: null }),
      history_items: [
        {
          item_id: "history-1",
          message_id: "msg-1",
          part_ids: { content: "msg-1:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "done",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-04-16T12:00:00Z",
        },
      ],
      active_live_session: null,
      active_run: null,
      timeline: null,
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");

    await waitFor(() => {
      const store = useSessionStore.getState();
      const state = store.sessionsByKey[sessionKey];
      expect(state?.liveSessionId).toBeNull();
      expect(state?.connection).toBe("disconnected");
      expect(state?.lastEventSeq).toBe(0);
      expect(store.liveSessionIndex["stale-live"]).toBeUndefined();
    });
    expect(screen.getByText("Composer can create true")).toBeInTheDocument();
    expect(screen.getByText("Composer input enabled true")).toBeInTheDocument();
    expect(screen.getByText("Composer live session")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Submit Expanded" }));

    await waitFor(() => expect(sendSessionMessage).toHaveBeenCalledTimes(1));
    expect(sendSessionMessage).toHaveBeenCalledWith("session-1", expect.objectContaining({
      text: "review @docs and @images/diagram.png",
    }));
  });

  it("keeps previous saved messages visible while hydrating an active run timeline", async () => {
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "running", active_run_id: "live-processing" }),
      history_items: [
        {
          item_id: "history-1",
          message_id: "msg-1",
          part_ids: { content: "msg-1:content", file_paths: [], image_attachments: [] },
          role: "user",
          content: "/plan",
          file_paths: [],
          image_attachments: [],
          markdown: false,
          historical: true,
          created_at: "2026-04-16T12:00:00Z",
        },
        {
          item_id: "history-2",
          message_id: "msg-2",
          part_ids: { content: "msg-2:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "Previous plan",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-04-16T12:01:00Z",
        },
        {
          item_id: "history-3",
          message_id: "msg-3",
          part_ids: { content: "msg-3:content", file_paths: [], image_attachments: [] },
          role: "user",
          content: "/review",
          file_paths: [],
          image_attachments: [],
          markdown: false,
          historical: true,
          created_at: "2026-04-16T12:02:00Z",
        },
      ],
      active_live_session: makeLiveSession({
        live_session_id: "live-processing",
        session_id: "session-1",
      }),
      timeline: {
        live_session_id: "live-processing",
        session_id: "session-1",
        runtime: null,
        input_enabled: false,
        wait_message: null,
        processing: { active: true, phase: "model_wait", message: "Working" },
        session_usage: null,
        turn_usage: null,
        session_ended: false,
        fatal_error: null,
        pending_user_questions: null,
        items: [
          {
            kind: "message",
            itemId: "live-plan-user",
            role: "user",
            content: "/plan",
            markdown: false,
            historical: true,
          },
          {
            kind: "message",
            itemId: "live-plan-assistant",
            role: "assistant",
            content: "Previous plan",
            markdown: true,
            historical: true,
          },
          {
            kind: "message",
            itemId: "live-current-user",
            role: "user",
            content: "/review",
            markdown: false,
            historical: true,
          },
          {
            kind: "thinking",
            itemId: "thinking-current",
            title: "Thinking",
            content: "reasoning",
          },
          {
            kind: "message",
            itemId: "message-current-assistant",
            role: "assistant",
            content: "Review result",
            markdown: true,
          },
        ],
        sub_agents: {},
        last_event_seq: 12,
      },
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Timeline 5")).toBeInTheDocument();
    const state = useSessionStore.getState().sessionsByKey[getSavedSessionKey("session-1")];
    expect(state?.liveSessionId).toBe("live-processing");
    expect(state?.lastEventSeq).toBe(12);
    expect(state?.items.map((item) => item.itemId)).toEqual([
      "history-1",
      "history-2",
      "history-3",
      "thinking-current",
      "message-current-assistant",
    ]);
    expect(vi.mocked(useLiveSessionEvents)).toHaveBeenCalledWith(
      getSavedSessionKey("session-1"),
      "live-processing",
      "session-1",
    );
  });

  it("dedupes persisted messages from an idle active live timeline", async () => {
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "running", active_run_id: "idle-live" }),
      history_items: [
        {
          item_id: "history-1",
          message_id: "msg-1",
          part_ids: { content: "msg-1:content", file_paths: [], image_attachments: [] },
          role: "user",
          content: "hi",
          file_paths: [],
          image_attachments: [],
          markdown: false,
          historical: true,
          created_at: "2026-05-03T20:17:33Z",
        },
        {
          item_id: "history-2",
          message_id: "msg-2",
          part_ids: { content: "msg-2:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "Hi! What would you like to work on in this repo?",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-05-03T20:17:38Z",
        },
      ],
      active_live_session: makeLiveSession({
        live_session_id: "idle-live",
        session_id: "session-1",
      }),
      active_run: null,
      timeline: {
        live_session_id: "idle-live",
        session_id: "session-1",
        runtime: null,
        input_enabled: true,
        wait_message: null,
        processing: null,
        session_usage: null,
        turn_usage: null,
        session_ended: false,
        fatal_error: null,
        pending_user_questions: null,
        items: [
          {
            kind: "message",
            itemId: "message-user",
            messageId: "msg-1",
            role: "user",
            content: "hi",
            markdown: false,
          },
          {
            kind: "tool_group",
            itemId: "tool-group-1",
            label: "Tool calls (2)",
            status: "completed",
            items: [],
          },
          {
            kind: "message",
            itemId: "message-assistant",
            messageId: "msg-2",
            role: "assistant",
            content: "Hi! What would you like to work on in this repo?",
            markdown: true,
          },
          {
            kind: "message",
            itemId: "message-live-extra",
            role: "assistant",
            content: "New live message",
            markdown: true,
          },
        ],
        sub_agents: {},
        last_event_seq: 31,
      },
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Timeline 4")).toBeInTheDocument();
    expect(screen.getByText("Composer live session idle-live")).toBeInTheDocument();
    const state = useSessionStore.getState().sessionsByKey[getSavedSessionKey("session-1")];
    expect(state?.items.map((item) => item.itemId)).toEqual([
      "history-1",
      "tool-group-1",
      "history-2",
      "message-live-extra",
    ]);
  });

  it("does not content-match repeated no-id messages to the wrong history item", async () => {
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "running", active_run_id: "live-repeat" }),
      history_items: [
        {
          item_id: "history-1",
          message_id: "",
          part_ids: { content: "history-1:content", file_paths: [], image_attachments: [] },
          role: "user",
          content: "continue",
          file_paths: [],
          image_attachments: [],
          markdown: false,
          historical: true,
          created_at: "2026-05-05T12:00:00Z",
        },
        {
          item_id: "history-2",
          message_id: "",
          part_ids: { content: "history-2:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "First answer",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-05-05T12:01:00Z",
        },
        {
          item_id: "history-3",
          message_id: "",
          part_ids: { content: "history-3:content", file_paths: [], image_attachments: [] },
          role: "user",
          content: "continue",
          file_paths: [],
          image_attachments: [],
          markdown: false,
          historical: true,
          created_at: "2026-05-05T12:02:00Z",
        },
      ],
      active_live_session: makeLiveSession({
        live_session_id: "live-repeat",
        session_id: "session-1",
      }),
      active_run: null,
      timeline: {
        live_session_id: "live-repeat",
        session_id: "session-1",
        runtime: null,
        input_enabled: false,
        wait_message: null,
        processing: { active: true, phase: "model_wait", message: "Working" },
        session_usage: null,
        turn_usage: null,
        session_ended: false,
        fatal_error: null,
        pending_user_questions: null,
        items: [
          {
            kind: "message",
            itemId: "message-current-user",
            role: "user",
            content: "continue",
            markdown: false,
          },
          {
            kind: "thinking",
            itemId: "thinking-current",
            title: "Thinking",
            content: "working",
          },
          {
            kind: "message",
            itemId: "message-current-assistant",
            role: "assistant",
            content: "Working on it",
            markdown: true,
          },
        ],
        sub_agents: {},
        last_event_seq: 14,
      },
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Timeline 6")).toBeInTheDocument();
    const state = useSessionStore.getState().sessionsByKey[getSavedSessionKey("session-1")];
    expect(state?.items.map((item) => item.itemId)).toEqual([
      "history-1",
      "history-2",
      "history-3",
      "message-current-user",
      "thinking-current",
      "message-current-assistant",
    ]);
  });

  it("does not content-match a unique no-id live message to older history", async () => {
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "running", active_run_id: "live-continue" }),
      history_items: [
        {
          item_id: "history-1",
          message_id: "",
          part_ids: { content: "history-1:content", file_paths: [], image_attachments: [] },
          role: "user",
          content: "continue",
          file_paths: [],
          image_attachments: [],
          markdown: false,
          historical: true,
          created_at: "2026-05-05T12:00:00Z",
        },
        {
          item_id: "history-2",
          message_id: "",
          part_ids: { content: "history-2:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "Previous answer",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-05-05T12:01:00Z",
        },
      ],
      active_live_session: makeLiveSession({
        live_session_id: "live-continue",
        session_id: "session-1",
      }),
      active_run: null,
      timeline: {
        live_session_id: "live-continue",
        session_id: "session-1",
        runtime: null,
        input_enabled: false,
        wait_message: null,
        processing: { active: true, phase: "model_wait", message: "Working" },
        session_usage: null,
        turn_usage: null,
        session_ended: false,
        fatal_error: null,
        pending_user_questions: null,
        items: [
          {
            kind: "message",
            itemId: "message-current-user",
            role: "user",
            content: "continue",
            markdown: false,
          },
          {
            kind: "thinking",
            itemId: "thinking-current",
            title: "Thinking",
            content: "working",
          },
          {
            kind: "message",
            itemId: "message-current-assistant",
            role: "assistant",
            content: "Working on it",
            markdown: true,
          },
        ],
        sub_agents: {},
        last_event_seq: 15,
      },
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Timeline 5")).toBeInTheDocument();
    const state = useSessionStore.getState().sessionsByKey[getSavedSessionKey("session-1")];
    expect(state?.items.map((item) => item.itemId)).toEqual([
      "history-1",
      "history-2",
      "message-current-user",
      "thinking-current",
      "message-current-assistant",
    ]);
  });

  it("keeps refreshed work traces anchored to their original turns", async () => {
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "ended", active_run_id: null }),
      history_items: [
        {
          item_id: "history-user-1",
          message_id: "msg-user-1",
          part_ids: { content: "msg-user-1:content", file_paths: [], image_attachments: [] },
          role: "user",
          content: "/plan",
          file_paths: [],
          image_attachments: [],
          markdown: false,
          historical: true,
          created_at: "2026-05-05T12:00:00Z",
        },
        {
          item_id: "history-assistant-1",
          message_id: "msg-assistant-1",
          part_ids: { content: "msg-assistant-1:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "Plan result",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-05-05T12:01:00Z",
        },
        {
          item_id: "history-user-2",
          message_id: "msg-user-2",
          part_ids: { content: "msg-user-2:content", file_paths: [], image_attachments: [] },
          role: "user",
          content: "/review",
          file_paths: [],
          image_attachments: [],
          markdown: false,
          historical: true,
          created_at: "2026-05-05T12:02:00Z",
        },
        {
          item_id: "history-assistant-2",
          message_id: "msg-assistant-2",
          part_ids: { content: "msg-assistant-2:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "Review result",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-05-05T12:03:00Z",
        },
      ],
      active_live_session: null,
      active_run: null,
      timeline: {
        live_session_id: "completed-live-1",
        session_id: "session-1",
        runtime: null,
        input_enabled: true,
        wait_message: null,
        processing: null,
        session_usage: null,
        turn_usage: null,
        session_ended: true,
        fatal_error: null,
        pending_user_questions: null,
        items: [
          {
            kind: "message",
            itemId: "snapshot-user-1",
            messageId: "msg-user-1",
            role: "user",
            content: "/plan",
            markdown: false,
          },
          {
            kind: "thinking",
            itemId: "thinking-plan",
            title: "Thinking",
            content: "planning",
          },
          {
            kind: "tool_group",
            itemId: "tool-plan",
            label: "Tool calls",
            status: "completed",
            items: [],
          },
          {
            kind: "message",
            itemId: "snapshot-assistant-1",
            messageId: "msg-assistant-1",
            role: "assistant",
            content: "Plan result",
            markdown: true,
          },
          {
            kind: "message",
            itemId: "snapshot-user-1-replayed",
            messageId: "msg-user-1",
            role: "user",
            content: "/plan",
            markdown: false,
          },
          {
            kind: "message",
            itemId: "snapshot-assistant-1-replayed",
            messageId: "msg-assistant-1",
            role: "assistant",
            content: "Plan result",
            markdown: true,
          },
          {
            kind: "message",
            itemId: "snapshot-user-2",
            messageId: "msg-user-2",
            role: "user",
            content: "/review",
            markdown: false,
          },
          {
            kind: "thinking",
            itemId: "thinking-review",
            title: "Thinking",
            content: "reviewing",
          },
          {
            kind: "tool_group",
            itemId: "tool-review",
            label: "Tool calls",
            status: "completed",
            items: [],
          },
          {
            kind: "message",
            itemId: "snapshot-assistant-2",
            messageId: "msg-assistant-2",
            role: "assistant",
            content: "Review result",
            markdown: true,
          },
        ],
        sub_agents: {},
        last_event_seq: 24,
      },
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Timeline 8")).toBeInTheDocument();
    const state = useSessionStore.getState().sessionsByKey[getSavedSessionKey("session-1")];
    expect(state?.items.map((item) => item.itemId)).toEqual([
      "history-user-1",
      "thinking-plan",
      "tool-plan",
      "history-assistant-1",
      "history-user-2",
      "thinking-review",
      "tool-review",
      "history-assistant-2",
    ]);
  });

  it("keeps overlapping run work traces before their assistant response", async () => {
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "ended", active_run_id: null }),
      history_items: [
        {
          item_id: "msg-1",
          message_id: "msg-1",
          part_ids: { content: "msg-1:content", file_paths: [], image_attachments: [] },
          role: "user",
          content: "/plan",
          file_paths: [],
          image_attachments: [],
          markdown: false,
          historical: true,
          created_at: "2026-05-05T12:00:00Z",
        },
        {
          item_id: "msg-2",
          message_id: "msg-2",
          part_ids: { content: "msg-2:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "this is a test",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-05-05T12:01:00Z",
        },
        {
          item_id: "msg-3",
          message_id: "msg-3",
          part_ids: { content: "msg-3:content", file_paths: [], image_attachments: [] },
          role: "user",
          content: "say again this is a test",
          file_paths: [],
          image_attachments: [],
          markdown: false,
          historical: true,
          created_at: "2026-05-05T12:02:00Z",
        },
        {
          item_id: "msg-4",
          message_id: "msg-4",
          part_ids: { content: "msg-4:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "this is a test",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-05-05T12:03:00Z",
        },
      ],
      active_live_session: null,
      active_run: null,
      timeline: {
        live_session_id: "latest-live",
        session_id: "session-1",
        runtime: null,
        input_enabled: true,
        wait_message: null,
        processing: null,
        session_usage: null,
        turn_usage: null,
        session_ended: true,
        fatal_error: null,
        pending_user_questions: null,
        items: [
          {
            kind: "message",
            itemId: "msg-1",
            messageId: "msg-1",
            role: "user",
            content: "/plan",
            markdown: false,
          },
          {
            kind: "thinking",
            itemId: "thinking-plan",
            title: "Thinking",
            content: "planning",
          },
          {
            kind: "message",
            itemId: "msg-2",
            messageId: "msg-2",
            role: "assistant",
            content: "this is a test",
            markdown: true,
          },
          {
            kind: "message",
            itemId: "msg-1-replayed",
            messageId: "msg-1",
            role: "user",
            content: "/plan",
            markdown: false,
          },
          {
            kind: "message",
            itemId: "msg-2-replayed",
            messageId: "msg-2",
            role: "assistant",
            content: "this is a test",
            markdown: true,
          },
          {
            kind: "message",
            itemId: "msg-3",
            messageId: "msg-3",
            role: "user",
            content: "say again this is a test",
            markdown: false,
          },
          {
            kind: "thinking",
            itemId: "thinking-repeat",
            title: "Thinking",
            content: "repeating",
          },
          {
            kind: "message",
            itemId: "msg-4",
            messageId: "msg-4",
            role: "assistant",
            content: "this is a test",
            markdown: true,
          },
        ],
        sub_agents: {},
        last_event_seq: 28,
      },
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Timeline 6")).toBeInTheDocument();
    const state = useSessionStore.getState().sessionsByKey[getSavedSessionKey("session-1")];
    expect(state?.items.map((item) => item.itemId)).toEqual([
      "msg-1",
      "thinking-plan",
      "msg-2",
      "msg-3",
      "thinking-repeat",
      "msg-4",
    ]);
  });

  it("keeps pre-history active snapshot work before saved messages", async () => {
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "running", active_run_id: "live-1" }),
      history_items: [
        {
          item_id: "history-user",
          message_id: "msg-user",
          part_ids: { content: "msg-user:content", file_paths: [], image_attachments: [] },
          role: "user",
          content: "/refine-task",
          file_paths: [],
          image_attachments: [],
          markdown: false,
          historical: true,
          created_at: "2026-05-17T09:20:34Z",
        },
        {
          item_id: "history-assistant",
          message_id: "msg-assistant",
          part_ids: { content: "msg-assistant:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "Refined task",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-05-17T09:22:45Z",
        },
      ],
      active_live_session: makeLiveSession({
        live_session_id: "live-1",
        session_id: "session-1",
        status: "running",
      }),
      active_run: null,
      timeline: {
        live_session_id: "live-1",
        session_id: "session-1",
        runtime: null,
        input_enabled: true,
        wait_message: null,
        processing: null,
        session_usage: null,
        turn_usage: null,
        session_ended: false,
        fatal_error: null,
        pending_user_questions: null,
        items: [
          {
            kind: "thinking",
            itemId: "thinking-before-user",
            title: "Thinking",
            content: "preparing",
            created_at: "2026-05-17T09:20:29Z",
          },
          {
            kind: "message",
            itemId: "pre-user-assistant",
            role: "assistant",
            content: "I’ll inspect first.",
            markdown: true,
            created_at: "2026-05-17T09:20:30Z",
          },
          {
            kind: "message",
            itemId: "snapshot-user",
            messageId: "msg-user",
            role: "user",
            content: "/refine-task",
            markdown: false,
            created_at: "2026-05-17T09:20:34Z",
          },
          {
            kind: "thinking",
            itemId: "thinking-refine",
            title: "Thinking",
            content: "refining",
            created_at: "2026-05-17T09:20:38Z",
          },
          {
            kind: "message",
            itemId: "snapshot-assistant",
            messageId: "msg-assistant",
            role: "assistant",
            content: "Refined task",
            markdown: true,
            created_at: "2026-05-17T09:22:45Z",
          },
        ],
        sub_agents: {},
        last_event_seq: 20,
      },
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Timeline 5")).toBeInTheDocument();
    const state = useSessionStore.getState().sessionsByKey[getSavedSessionKey("session-1")];
    expect(state?.items.map((item) => item.itemId)).toEqual([
      "history-user",
      "thinking-before-user",
      "pre-user-assistant",
      "thinking-refine",
      "history-assistant",
    ]);
  });

  it("keeps duplicate historical work traces anchored before later saved messages", async () => {
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "ended", active_run_id: null }),
      history_items: [
        {
          item_id: "history-user-1",
          message_id: "msg-user-1",
          part_ids: { content: "msg-user-1:content", file_paths: [], image_attachments: [] },
          role: "user",
          content: "run the test",
          file_paths: [],
          image_attachments: [],
          markdown: false,
          historical: true,
          created_at: "2026-05-05T12:00:00Z",
        },
        {
          item_id: "history-assistant-1",
          message_id: "msg-assistant-1",
          part_ids: { content: "msg-assistant-1:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "this is a test",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-05-05T12:01:00Z",
        },
        {
          item_id: "history-user-2",
          message_id: "msg-user-2",
          part_ids: { content: "msg-user-2:content", file_paths: [], image_attachments: [] },
          role: "user",
          content: "run it again",
          file_paths: [],
          image_attachments: [],
          markdown: false,
          historical: true,
          created_at: "2026-05-05T12:02:00Z",
        },
        {
          item_id: "history-assistant-2",
          message_id: "msg-assistant-2",
          part_ids: { content: "msg-assistant-2:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "this is a test",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-05-05T12:03:00Z",
        },
        {
          item_id: "history-assistant-final",
          message_id: "msg-assistant-final",
          part_ids: { content: "msg-assistant-final:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "final answer",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-05-05T12:04:00Z",
        },
      ],
      active_live_session: null,
      active_run: null,
      timeline: {
        live_session_id: "historical-run-1",
        session_id: "session-1",
        runtime: null,
        input_enabled: true,
        wait_message: null,
        processing: null,
        session_usage: null,
        turn_usage: null,
        session_ended: true,
        fatal_error: null,
        pending_user_questions: null,
        items: [
          {
            kind: "message",
            itemId: "historical-run-1:assistant-1",
            role: "assistant",
            content: "this is a test",
            markdown: true,
            historical: true,
          },
          {
            kind: "tool_group",
            itemId: "historical-run-1:tool-group-8",
            label: "Tool calls",
            status: "completed",
            items: [],
          },
          {
            kind: "message",
            itemId: "historical-run-1:assistant-duplicate",
            role: "assistant",
            content: "this is a test",
            markdown: true,
            historical: true,
          },
        ],
        sub_agents: {},
        last_event_seq: 32,
      },
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Timeline 6")).toBeInTheDocument();
    const state = useSessionStore.getState().sessionsByKey[getSavedSessionKey("session-1")];
    expect(state?.items.map((item) => item.itemId)).toEqual([
      "history-user-1",
      "history-assistant-1",
      "historical-run-1:tool-group-8",
      "history-user-2",
      "history-assistant-2",
      "history-assistant-final",
    ]);
  });

  it("keeps unmatched historical model output messages when reopening a saved session", async () => {
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "ended", active_run_id: null }),
      history_items: [
        {
          item_id: "history-user",
          message_id: "msg-user",
          part_ids: { content: "msg-user:content", file_paths: [], image_attachments: [] },
          role: "user",
          content: "check the default tab",
          file_paths: [],
          image_attachments: [],
          markdown: false,
          historical: true,
          created_at: "2026-05-13T22:02:42Z",
        },
        {
          item_id: "history-final",
          message_id: "msg-final",
          part_ids: { content: "msg-final:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "Ensured.",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-05-13T22:04:24Z",
        },
      ],
      active_live_session: null,
      active_run: null,
      timeline: {
        live_session_id: "historical-run-1",
        session_id: "session-1",
        runtime: null,
        input_enabled: false,
        wait_message: null,
        processing: null,
        session_usage: null,
        turn_usage: null,
        session_ended: true,
        fatal_error: null,
        pending_user_questions: null,
        items: [
          {
            kind: "message",
            itemId: "historical-run-1:msg-user",
            message_id: "msg-user",
            role: "user",
            content: "check the default tab",
            markdown: false,
            historical: true,
          },
          {
            kind: "message",
            itemId: "historical-run-1:message-126",
            role: "assistant",
            content: "I’ll verify the settings default tab in the source/tests.",
            markdown: true,
            historical: true,
          },
          {
            kind: "tool_group",
            itemId: "historical-run-1:tool-group-127",
            label: "Tool calls",
            status: "completed",
            items: [],
          },
          {
            kind: "message",
            itemId: "historical-run-1:msg-final",
            message_id: "msg-final",
            role: "assistant",
            content: "Ensured.",
            markdown: true,
            historical: true,
          },
        ],
        sub_agents: {},
        last_event_seq: 689,
      },
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Timeline 4")).toBeInTheDocument();
    const state = useSessionStore.getState().sessionsByKey[getSavedSessionKey("session-1")];
    expect(state?.items.map((item) => item.itemId)).toEqual([
      "history-user",
      "historical-run-1:message-126",
      "historical-run-1:tool-group-127",
      "history-final",
    ]);
    expect(state?.items).toEqual(expect.arrayContaining([
      expect.objectContaining({
        itemId: "historical-run-1:message-126",
        content: "I’ll verify the settings default tab in the source/tests.",
      }),
    ]));
  });

  it("keeps pre-compaction work traces before later active-run messages", async () => {
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "running", active_run_id: "review-run" }),
      history_items: [
        {
          item_id: "compact-system",
          message_id: "msg-compact-system",
          part_ids: { content: "msg-compact-system:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "[compacted context]",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-05-08T08:57:15Z",
        },
        {
          item_id: "compact-reference",
          message_id: "msg-compact-reference",
          part_ids: { content: "msg-compact-reference:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "[compacted context — reference only] summary",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-05-08T08:57:15Z",
        },
        {
          item_id: "history-user-original",
          message_id: "msg-user-after-compact",
          part_ids: { content: "msg-user-after-compact:content", file_paths: [], image_attachments: [] },
          role: "user",
          content: "refactor the navigation",
          file_paths: [],
          image_attachments: [],
          markdown: false,
          historical: true,
          created_at: "2026-05-08T08:57:15Z",
        },
        {
          item_id: "history-assistant-summary",
          message_id: "msg-assistant-after-compact",
          part_ids: { content: "msg-assistant-after-compact:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "refactor complete",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-05-08T09:03:13Z",
        },
        {
          item_id: "history-user-review",
          message_id: "msg-user-review",
          part_ids: { content: "msg-user-review:content", file_paths: [], image_attachments: [] },
          role: "user",
          content: "/review",
          file_paths: [],
          image_attachments: [],
          markdown: false,
          historical: true,
          created_at: "2026-05-08T09:15:52Z",
        },
        {
          item_id: "history-assistant-review",
          message_id: "msg-assistant-review",
          part_ids: { content: "msg-assistant-review:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "review findings",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-05-08T09:18:06Z",
        },
      ],
      active_live_session: null,
      active_run: makeLiveSession({ live_session_id: "review-run", session_id: "session-1" }),
      timeline: {
        live_session_id: "review-run",
        session_id: "session-1",
        runtime: null,
        input_enabled: false,
        wait_message: null,
        processing: null,
        session_usage: null,
        turn_usage: null,
        session_ended: false,
        fatal_error: null,
        pending_user_questions: null,
        items: [
          {
            kind: "message",
            itemId: "completed-run:old-user",
            message_id: "msg-stale-user-before-compact",
            role: "user",
            content: "refactor the navigation",
            markdown: false,
            historical: true,
          },
          {
            kind: "tool_group",
            itemId: "completed-run:tool-group-1",
            label: "Tool calls",
            status: "completed",
            items: [],
          },
          {
            kind: "message",
            itemId: "completed-run:old-assistant",
            message_id: "msg-assistant-after-compact",
            role: "assistant",
            content: "refactor complete",
            markdown: true,
            historical: true,
          },
          {
            kind: "message",
            itemId: "history-user-review",
            message_id: "msg-user-review",
            role: "user",
            content: "/review",
            markdown: false,
          },
          {
            kind: "tool_group",
            itemId: "tool-group-review",
            label: "Tool calls",
            status: "completed",
            items: [],
          },
          {
            kind: "message",
            itemId: "history-assistant-review",
            message_id: "msg-assistant-review",
            role: "assistant",
            content: "review findings",
            markdown: true,
          },
        ],
        sub_agents: {},
        last_event_seq: 100,
      },
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Timeline 8")).toBeInTheDocument();
    const state = useSessionStore.getState().sessionsByKey[getSavedSessionKey("session-1")];
    expect(state?.items.map((item) => item.itemId)).toEqual([
      "completed-run:old-user",
      "completed-run:tool-group-1",
      "compact-system",
      "compact-reference",
      "history-assistant-summary",
      "history-user-review",
      "tool-group-review",
      "history-assistant-review",
    ]);
  });

  it("preserves pre-compaction messages whose rewritten tail has the same content", async () => {
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "ended" }),
      history_items: [
        {
          item_id: "compact-system",
          message_id: "msg-compact-system",
          part_ids: { content: "msg-compact-system:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "[compacted context]",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-05-08T08:57:15Z",
        },
        {
          item_id: "compact-reference",
          message_id: "msg-compact-reference",
          part_ids: { content: "msg-compact-reference:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "[compacted context — reference only] summary",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-05-08T08:57:15Z",
        },
        {
          item_id: "history-user-rewritten-tail",
          message_id: "msg-rewritten-tail",
          part_ids: { content: "msg-rewritten-tail:content", file_paths: [], image_attachments: [] },
          role: "user",
          content: "analyse the current branch edit",
          file_paths: [],
          image_attachments: [],
          markdown: false,
          historical: true,
          created_at: "2026-05-08T08:57:15Z",
        },
        {
          item_id: "history-assistant-after-compact",
          message_id: "msg-assistant-after-compact",
          part_ids: { content: "msg-assistant-after-compact:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "final answer after compaction",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-05-08T09:03:13Z",
        },
      ],
      active_live_session: null,
      active_run: null,
      timeline: {
        live_session_id: "combined-history",
        session_id: "session-1",
        runtime: null,
        input_enabled: true,
        wait_message: null,
        processing: null,
        session_usage: null,
        turn_usage: null,
        session_ended: true,
        fatal_error: null,
        pending_user_questions: null,
        items: [
          {
            kind: "message",
            itemId: "completed-run:old-user-before-compact",
            message_id: "msg-deleted-before-compact",
            role: "user",
            content: "analyse the current branch edit",
            markdown: false,
            historical: true,
            created_at: "2026-05-08T08:47:17Z",
          },
          {
            kind: "tool_group",
            itemId: "completed-run:tool-group-before-compact",
            label: "Tool calls",
            status: "completed",
            items: [],
          },
          {
            kind: "message",
            itemId: "later-run:history-user-rewritten-tail",
            message_id: "msg-rewritten-tail",
            role: "user",
            content: "analyse the current branch edit",
            markdown: false,
            historical: true,
            created_at: "2026-05-08T08:57:15Z",
          },
          {
            kind: "message",
            itemId: "history-assistant-after-compact",
            message_id: "msg-assistant-after-compact",
            role: "assistant",
            content: "final answer after compaction",
            markdown: true,
            historical: true,
          },
        ],
        sub_agents: {},
        last_event_seq: 100,
      },
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Timeline 5")).toBeInTheDocument();
    const state = useSessionStore.getState().sessionsByKey[getSavedSessionKey("session-1")];
    expect(state?.items.map((item) => item.itemId)).toEqual([
      "completed-run:old-user-before-compact",
      "completed-run:tool-group-before-compact",
      "compact-system",
      "compact-reference",
      "history-assistant-after-compact",
    ]);
  });

  it("anchors post-compaction stale snapshot messages by signature", async () => {
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "ended" }),
      history_items: [
        {
          item_id: "compact-system",
          message_id: "msg-compact-system",
          part_ids: { content: "msg-compact-system:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "[compacted context]",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-05-08T08:57:15Z",
        },
        {
          item_id: "history-user-after-compact",
          message_id: "msg-user-after-compact-rewritten",
          part_ids: { content: "msg-user-after-compact-rewritten:content", file_paths: [], image_attachments: [] },
          role: "user",
          content: "fix the compacted session display",
          file_paths: [],
          image_attachments: [],
          markdown: false,
          historical: true,
          created_at: "2026-05-08T09:00:00Z",
        },
        {
          item_id: "history-assistant-after-compact",
          message_id: "msg-assistant-after-compact-rewritten",
          part_ids: { content: "msg-assistant-after-compact-rewritten:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "display fixed",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-05-08T09:03:13Z",
        },
      ],
      active_live_session: null,
      active_run: null,
      timeline: {
        live_session_id: "combined-history",
        session_id: "session-1",
        runtime: null,
        input_enabled: true,
        wait_message: null,
        processing: null,
        session_usage: null,
        turn_usage: null,
        session_ended: true,
        fatal_error: null,
        pending_user_questions: null,
        items: [
          {
            kind: "message",
            itemId: "completed-run:stale-user-after-compact",
            message_id: "msg-stale-user-after-compact",
            role: "user",
            content: "fix the compacted session display",
            markdown: false,
            historical: true,
            created_at: "2026-05-08T09:00:00Z",
          },
          {
            kind: "message",
            itemId: "history-assistant-after-compact",
            message_id: "msg-assistant-after-compact-rewritten",
            role: "assistant",
            content: "display fixed",
            markdown: true,
            historical: true,
            created_at: "2026-05-08T09:03:13Z",
          },
        ],
        sub_agents: {},
        last_event_seq: 100,
      },
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Timeline 3")).toBeInTheDocument();
    const state = useSessionStore.getState().sessionsByKey[getSavedSessionKey("session-1")];
    expect(state?.items.map((item) => item.itemId)).toEqual([
      "compact-system",
      "history-user-after-compact",
      "history-assistant-after-compact",
    ]);
  });

  it("keeps Kanban-started continuation history in chronological order", async () => {
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "running", active_run_id: "kanban-continuation" }),
      history_items: [
        {
          item_id: "history-1",
          message_id: "msg-1",
          part_ids: { content: "msg-1:content", file_paths: [], image_attachments: [] },
          role: "user",
          content: "/plan\n# Task\ntest task",
          file_paths: [],
          image_attachments: [],
          markdown: false,
          historical: true,
          created_at: "2026-05-03T01:55:01Z",
        },
        {
          item_id: "history-2",
          message_id: "msg-2",
          part_ids: { content: "msg-2:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "this is a test",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-05-03T01:55:11Z",
        },
        {
          item_id: "history-3",
          message_id: "msg-3",
          part_ids: { content: "msg-3:content", file_paths: [], image_attachments: [] },
          role: "user",
          content: "/execute",
          file_paths: [],
          image_attachments: [],
          markdown: false,
          historical: true,
          created_at: "2026-05-03T01:55:12Z",
        },
        {
          item_id: "history-4",
          message_id: "msg-4",
          part_ids: { content: "msg-4:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "this is a test",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-05-03T01:55:16Z",
        },
        {
          item_id: "history-5",
          message_id: "msg-5",
          part_ids: { content: "msg-5:content", file_paths: [], image_attachments: [] },
          role: "user",
          content: "say this is a test again",
          file_paths: [],
          image_attachments: [],
          markdown: false,
          historical: true,
          created_at: "2026-05-03T19:30:05Z",
        },
      ],
      active_live_session: makeLiveSession({
        live_session_id: "kanban-continuation",
        session_id: "session-1",
      }),
      timeline: {
        live_session_id: "kanban-continuation",
        session_id: "session-1",
        runtime: null,
        input_enabled: false,
        wait_message: null,
        processing: null,
        session_usage: null,
        turn_usage: null,
        session_ended: false,
        fatal_error: null,
        pending_user_questions: null,
        items: [
          {
            kind: "message",
            itemId: "message-current-user",
            role: "user",
            content: "say this is a test again",
            markdown: false,
          },
          {
            kind: "message",
            itemId: "message-plan",
            role: "user",
            content: "/plan\n# Task\ntest task",
            markdown: false,
            historical: true,
          },
          {
            kind: "message",
            itemId: "message-plan-answer",
            role: "assistant",
            content: "this is a test",
            markdown: true,
            historical: true,
          },
          {
            kind: "message",
            itemId: "message-execute",
            role: "user",
            content: "/execute",
            markdown: false,
            historical: true,
          },
          {
            kind: "message",
            itemId: "message-execute-answer",
            role: "assistant",
            content: "this is a test",
            markdown: true,
            historical: true,
          },
          {
            kind: "thinking",
            itemId: "thinking-current",
            title: "Thinking",
            content: "working",
          },
          {
            kind: "message",
            itemId: "message-current-assistant",
            role: "assistant",
            content: "this is a test",
            markdown: true,
          },
        ],
        sub_agents: {},
        last_event_seq: 8,
      },
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Timeline 8")).toBeInTheDocument();
    const state = useSessionStore.getState().sessionsByKey[getSavedSessionKey("session-1")];
    expect(state?.items.map((item) => item.itemId)).toEqual([
      "history-1",
      "history-2",
      "history-3",
      "history-4",
      "history-5",
      "message-current-user",
      "thinking-current",
      "message-current-assistant",
    ]);
  });

  it("hydrates dormant web-session projections over saved history without reconnecting", async () => {
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "running", active_run_id: null }),
      history_items: [
        {
          item_id: "history-1",
          message_id: "msg-1",
          part_ids: { content: "msg-1:content", file_paths: [], image_attachments: [] },
          role: "user",
          content: "hi",
          file_paths: [],
          image_attachments: [],
          markdown: false,
          historical: true,
          created_at: "2026-05-03T20:10:37Z",
        },
        {
          item_id: "history-2",
          message_id: "msg-2",
          part_ids: { content: "msg-2:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "Hi! What would you like to work on in the workspace?",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-05-03T20:10:41Z",
        },
      ],
      active_live_session: null,
      active_run: null,
      timeline: {
        live_session_id: "dormant-web-session",
        session_id: "session-1",
        runtime: null,
        input_enabled: true,
        wait_message: null,
        processing: null,
        session_usage: null,
        turn_usage: null,
        session_ended: false,
        fatal_error: null,
        pending_user_questions: null,
        items: [
          {
            kind: "message",
            itemId: "message-user",
            role: "user",
            content: "hi",
            markdown: false,
          },
          {
            kind: "message",
            itemId: "notice-1",
            role: "notice",
            content: "Retrying... (1/3)",
            markdown: false,
          },
          {
            kind: "thinking",
            itemId: "thinking-1",
            title: "Working",
            content: "reasoning",
          },
          {
            kind: "message",
            itemId: "message-assistant",
            role: "assistant",
            content: "Hi! What would you like to work on in the workspace?",
            markdown: true,
          },
        ],
        sub_agents: {},
        last_event_seq: 21,
      },
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Timeline 4")).toBeInTheDocument();
    expect(screen.getByText("Composer live session")).toBeInTheDocument();
    expect(screen.getByText("Composer can create true")).toBeInTheDocument();
    const state = useSessionStore.getState().sessionsByKey[getSavedSessionKey("session-1")];
    expect(state?.liveSessionId).toBeNull();
    expect(state?.items.map((item) => item.itemId)).toEqual([
      "history-1",
      "notice-1",
      "thinking-1",
      "history-2",
    ]);
  });

  it("hydrates completed saved-session working trace from a persisted timeline", async () => {
    const user = userEvent.setup();

    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "ended", active_run_id: null }),
      history_items: [
        {
          item_id: "history-1",
          message_id: "msg-1",
          part_ids: { content: "msg-1:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "done",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-04-16T12:00:00Z",
        },
      ],
      active_live_session: null,
      active_run: null,
      timeline: {
        live_session_id: "ended-live-1",
        session_id: "session-1",
        runtime: null,
        input_enabled: false,
        wait_message: null,
        processing: null,
        session_usage: null,
        turn_usage: null,
        session_ended: true,
        fatal_error: null,
        pending_user_questions: null,
        items: [
          {
            kind: "thinking",
            itemId: "thinking-1",
            title: "Thinking",
            content: "reasoning",
          },
          {
            kind: "tool_group",
            itemId: "tool-group-1",
            label: "Tool calls",
            status: "completed",
            items: [{ text: "shell output" }],
          },
        ],
        sub_agents: {},
        last_event_seq: 12,
      },
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Timeline 3")).toBeInTheDocument();
    expect(screen.getByText("Composer can create true")).toBeInTheDocument();
    expect(screen.getByText("Composer live session")).toBeInTheDocument();
    const state = useSessionStore.getState().sessionsByKey[getSavedSessionKey("session-1")];
    expect(state?.items.map((item) => item.itemId)).toEqual([
      "history-1",
      "thinking-1",
      "tool-group-1",
    ]);
    expect(state?.liveSessionId).toBeNull();
    expect(vi.mocked(useLiveSessionEvents)).toHaveBeenCalledWith(
      getSavedSessionKey("session-1"),
      null,
      "session-1",
    );

    await user.click(screen.getByRole("button", { name: "Submit Expanded" }));
    await waitFor(() => expect(sendSessionMessage).toHaveBeenCalledTimes(1));
    expect(sendSessionMessage).toHaveBeenCalledWith("session-1", {
      text: "review @docs and @images/diagram.png",
      file_paths: ["docs/spec.md"],
      image_paths: ["images/diagram.png"],
      image_upload_ids: ["saved-upload-1"],
      profile_id: "analysis",
      interactive_mode: true,
      include_tool_history: false,
      follow_up_delivery: null,
    });
  });

  it("preserves turn usage when a persisted timeline message is deduped with history", async () => {
    const turnUsage = {
      usage: makeUsage({ estimated_cost_usd: 0.012 }),
      elapsed_seconds: 5.5,
    };
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "ended", active_run_id: null }),
      history_items: [
        {
          item_id: "history-1",
          message_id: "msg-1",
          part_ids: { content: "msg-1:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "done",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-04-16T12:00:00Z",
        },
      ],
      active_live_session: null,
      active_run: null,
      timeline: {
        live_session_id: "ended-live-1",
        session_id: "session-1",
        runtime: null,
        input_enabled: false,
        wait_message: null,
        processing: null,
        session_usage: null,
        turn_usage: null,
        session_ended: true,
        fatal_error: null,
        pending_user_questions: null,
        items: [
          {
            kind: "message",
            itemId: "message-1",
            item_id: "message-1",
            message_id: "msg-1",
            role: "assistant",
            content: "done",
            markdown: true,
            turn_usage: turnUsage,
          },
        ],
        sub_agents: {},
        last_event_seq: 12,
      },
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");

    await screen.findByText("Timeline 1");
    const state = useSessionStore.getState().sessionsByKey[getSavedSessionKey("session-1")];
    expect(state?.items[0]).toEqual(expect.objectContaining({
      itemId: "history-1",
      turnUsage: {
        usage: makeUsage({ estimated_cost_usd: 0.012 }),
        elapsedSeconds: 5.5,
      },
    }));
  });

  it("opens a responsive profile menu for long model names", async () => {
    const user = userEvent.setup();
    const baseConfig = makeConfigBootstrap();
    const analysisProfile = baseConfig.model_profiles[0];
    const longProfile = {
      ...analysisProfile,
      id: "long-profile",
      name: "Claude Sonnet Extra Long Model Profile",
      model: "claude-sonnet-4-6-with-a-very-long-deployment-name",
      is_active_default: false,
      resolved_runtime: {
        ...analysisProfile.resolved_runtime,
        profile_id: "long-profile",
        model: "claude-sonnet-4-6-with-a-very-long-deployment-name",
      },
    };

    vi.mocked(fetchConfigBootstrap).mockResolvedValue({
      ...baseConfig,
      model_profiles: [analysisProfile, longProfile],
    });

    renderSessionRoute("/sessions");

    const trigger = await screen.findByRole("button", { name: "Model profile: Analysis" });
    await user.click(trigger);

    const menu = screen.getByRole("menu");
    expect(menu).toHaveAttribute("data-profile-selector-content");
    const option = within(menu).getByText("Analysis").closest("[role='menuitem']");
    expect(option).toHaveAttribute("data-profile-option");
    expect(option).toHaveAttribute("data-selected", "true");
    expect(screen.getByText("claude-sonnet-4-6-with-a-very-long-deployment-name")).toBeInTheDocument();
  });

  it("allows changing the profile for a dormant saved session after restart", async () => {
    const user = userEvent.setup();
    const baseConfig = makeConfigBootstrap();
    const analysisProfile = baseConfig.model_profiles[0];
    const reviewProfile = {
      ...analysisProfile,
      id: "review",
      name: "Review",
      model: "gpt-5.4-mini",
      is_active_default: false,
      resolved_runtime: {
        ...analysisProfile.resolved_runtime,
        profile_id: "review",
        model: "gpt-5.4-mini",
      },
    };

    vi.mocked(fetchConfigBootstrap).mockResolvedValue({
      ...baseConfig,
      model_profiles: [analysisProfile, reviewProfile],
    });
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "ended", active_run_id: null }),
      history_items: [],
      active_live_session: null,
      active_run: null,
      timeline: {
        live_session_id: "completed-live-1",
        session_id: "session-1",
        runtime: null,
        input_enabled: false,
        wait_message: null,
        processing: null,
        session_usage: null,
        turn_usage: null,
        session_ended: true,
        fatal_error: null,
        pending_user_questions: null,
        items: [],
        sub_agents: {},
        last_event_seq: 12,
      },
    } satisfies SessionDetailPayload);
    vi.mocked(setSessionProfile).mockResolvedValue(makeLiveSession({
      live_session_id: "session-1",
      session_id: "session-1",
      status: "idle",
      profile_id: "review",
      model: "gpt-5.4-mini",
    }));

    renderSessionRoute("/sessions/session-1");

    const trigger = await screen.findByRole("button", { name: "Model profile: Analysis" });
    expect(trigger).toBeEnabled();
    await user.click(trigger);
    await user.click(await screen.findByText("Review"));

    await waitFor(() => expect(setSessionProfile).toHaveBeenCalledWith("session-1", "review"));
    expect(setActiveModelProfile).not.toHaveBeenCalled();
  });

  it("keeps blank-session profile changes on the active default", async () => {
    const user = userEvent.setup();
    const baseConfig = makeConfigBootstrap();
    const analysisProfile = baseConfig.model_profiles[0];
    const reviewProfile = {
      ...analysisProfile,
      id: "review",
      name: "Review",
      model: "gpt-5.4-mini",
      is_active_default: false,
      resolved_runtime: {
        ...analysisProfile.resolved_runtime,
        profile_id: "review",
        model: "gpt-5.4-mini",
      },
    };

    vi.mocked(fetchConfigBootstrap).mockResolvedValue({
      ...baseConfig,
      model_profiles: [analysisProfile, reviewProfile],
    });
    vi.mocked(setActiveModelProfile).mockResolvedValue({
      active_profile_id: "review",
      config_revision: "rev-2",
    });

    renderSessionRoute("/sessions");

    const trigger = await screen.findByRole("button", { name: "Model profile: Analysis" });
    await user.click(trigger);
    await user.click(await screen.findByText("Review"));

    await waitFor(() => expect(setActiveModelProfile).toHaveBeenCalledWith("review", "rev-1"));
    expect(setSessionProfile).not.toHaveBeenCalled();
  });

  it("dedupes dormant timeline overlays by historical ids and signatures", async () => {
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "ended", active_run_id: null }),
      history_items: [
        {
          item_id: "history-1",
          message_id: "msg-1",
          part_ids: { content: "msg-1:content", file_paths: [], image_attachments: [] },
          role: "user",
          content: "hi",
          file_paths: [],
          image_attachments: [],
          markdown: false,
          historical: true,
          created_at: "2026-04-16T12:00:00Z",
        },
        {
          item_id: "history-2",
          message_id: "msg-2",
          part_ids: { content: "msg-2:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "hello",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-04-16T12:01:00Z",
        },
      ],
      active_live_session: null,
      active_run: null,
      timeline: {
        live_session_id: "ended-live-1",
        session_id: "session-1",
        runtime: null,
        input_enabled: false,
        wait_message: null,
        processing: null,
        session_usage: null,
        turn_usage: null,
        session_ended: true,
        fatal_error: null,
        pending_user_questions: null,
        items: [
          {
            kind: "message",
            itemId: "history-1",
            role: "user",
            content: "hi",
            markdown: false,
          },
          {
            kind: "message",
            itemId: "live-assistant-copy",
            role: "assistant",
            content: "hello",
            markdown: true,
          },
          {
            kind: "thinking",
            itemId: "thinking-1",
            title: "Thinking",
            content: "reasoning",
          },
          {
            kind: "tool_group",
            itemId: "tool-group-1",
            label: "Tool calls",
            status: "completed",
            items: [],
          },
        ],
        sub_agents: {},
        last_event_seq: 12,
      },
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Timeline 4")).toBeInTheDocument();
    const state = useSessionStore.getState().sessionsByKey[getSavedSessionKey("session-1")];
    expect(state?.items.map((item) => item.itemId)).toEqual([
      "history-1",
      "history-2",
      "thinking-1",
      "tool-group-1",
    ]);
    expect(state?.liveSessionId).toBeNull();
  });

  it("merges completed Kanban timelines with saved history without duplicates", async () => {
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "ended", active_run_id: null }),
      history_items: [
        {
          item_id: "history-1",
          message_id: "msg-1",
          part_ids: { content: "msg-1:content", file_paths: [], image_attachments: [] },
          role: "user",
          content: "Investigate",
          file_paths: [],
          image_attachments: [],
          markdown: false,
          historical: true,
          created_at: "2026-04-16T12:00:00Z",
        },
        {
          item_id: "history-2",
          message_id: "msg-2",
          part_ids: { content: "msg-2:content", file_paths: [], image_attachments: [] },
          role: "assistant",
          content: "Done.",
          file_paths: [],
          image_attachments: [],
          markdown: true,
          historical: true,
          created_at: "2026-04-16T12:01:00Z",
        },
      ],
      active_live_session: null,
      active_run: null,
      timeline: {
        live_session_id: "task-live-1",
        session_id: "session-1",
        runtime: null,
        input_enabled: false,
        wait_message: null,
        processing: null,
        session_usage: null,
        turn_usage: null,
        session_ended: true,
        fatal_error: null,
        pending_user_questions: null,
        items: [
          {
            kind: "message",
            itemId: "message-1",
            role: "assistant",
            content: "Done.",
            markdown: true,
          },
          {
            kind: "thinking",
            itemId: "thinking-1",
            title: "Thinking",
            content: "reasoning",
          },
        ],
        sub_agents: {},
        last_event_seq: 9,
      },
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Timeline 3")).toBeInTheDocument();
    expect(screen.getByText("Composer can create true")).toBeInTheDocument();
    expect(screen.getByText("Composer live session")).toBeInTheDocument();
    const state = useSessionStore.getState().sessionsByKey[getSavedSessionKey("session-1")];
    expect(state?.items.map((item) => item.itemId)).toEqual([
      "history-1",
      "history-2",
      "thinking-1",
    ]);
    expect(state?.liveSessionId).toBeNull();
  });

  it("keeps the composer disabled between tool phases until input state enables it", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord(),
      history_items: [],
      active_live_session: makeLiveSession({
        live_session_id: "live-processing",
        session_id: "session-1",
      }),
      timeline: {
        live_session_id: "live-processing",
        session_id: "session-1",
        runtime: null,
        input_enabled: false,
        wait_message: null,
        processing: null,
        session_usage: null,
        turn_usage: null,
        session_ended: false,
        fatal_error: null,
        pending_user_questions: null,
        items: [],
        sub_agents: {},
        last_event_seq: 4,
      },
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Composer live session live-processing")).toBeInTheDocument();
    expect(screen.getByText("Composer input enabled false")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Interrupt current run" })).toBeEnabled();
    expect(screen.getByText("Connection disconnected")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Interrupt current run" }));
    await waitFor(() => {
      expect(interruptSession).toHaveBeenCalledWith("session-1");
    });

    act(() => {
      useSessionStore.setState((state) => {
        const sessionKey = getSavedSessionKey("session-1");
        const current = state.sessionsByKey[sessionKey];
        if (!current) return state;
        return {
          ...state,
          sessionsByKey: {
            ...state.sessionsByKey,
            [sessionKey]: {
              ...current,
              inputEnabled: true,
            },
          },
        };
      });
    });

    await waitFor(() => {
      expect(screen.getByText("Composer input enabled true")).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Interrupt current run" })).not.toBeInTheDocument();
    });
  });

  it("routes shell-card interrupts to the targeted model tool call", async () => {
    vi.mocked(interruptSessionToolCall).mockReturnValue(
      new Promise(() => {}),
    );
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord(),
      history_items: [],
      active_live_session: makeLiveSession({
        live_session_id: "live-processing",
        session_id: "session-1",
      }),
      timeline: null,
      active_run: null,
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");
    await screen.findByText("Timeline 0");

    const onInterruptShellTool = latestSessionTimelineProps()
      .onInterruptShellTool;
    expect(onInterruptShellTool).toEqual(expect.any(Function));
    act(() => {
      (onInterruptShellTool as (callId: string) => void)("call-shell");
    });

    await waitFor(() => {
      expect(interruptSessionToolCall).toHaveBeenCalledWith(
        "session-1",
        "call-shell",
        null,
      );
      expect(
        latestSessionTimelineProps().interruptingShellCallId,
      ).toBe("call-shell");
    });
  });

  it.each(["questions", "form"])("submits hydrated pending %s through the saved-session endpoint", async (kind) => {
    const user = userEvent.setup();

    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "waiting_for_input", active_run_id: "live-question" }),
      history_items: [],
      active_live_session: makeLiveSession({
        live_session_id: "live-question",
        session_id: "session-1",
        status: "waiting_for_input",
      }),
      timeline: {
        live_session_id: "live-question",
        session_id: "session-1",
        runtime: null,
        input_enabled: false,
        wait_message: null,
        processing: { active: true, phase: "model_wait", message: "Waiting for input" },
        session_usage: null,
        turn_usage: null,
        session_ended: false,
        fatal_error: null,
        pending_user_questions: kind === "form" ? {
          prompt_id: "form-1",
          questions: [],
          form: { title: "Configure", fields: [{ id: "docs", kind: "toggle", label: "Include docs" }] },
        } : {
          prompt_id: "ask-1",
          questions: [
            {
              question_id: "q-1",
              question: "Which API style should I use?",
              suggestions: ["Use REST", "Use GraphQL", "Use SSE"],
              recommended_suggestion_index: 0,
            },
          ],
        },
        items: [],
        sub_agents: {},
        last_event_seq: 7,
      },
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");

    if (kind === "form") {
      await user.click(await screen.findByRole("switch", { name: "Include docs" }));
      await user.click(screen.getByRole("button", { name: "Continue" }));
      await waitFor(() => expect(submitSessionQuestionResponse).toHaveBeenCalledWith("session-1", {
        prompt_id: "form-1", answers: [], form_response: { status: "submitted", values: { docs: true } },
      }));
      return;
    }
    expect(await screen.findByText("Assistant needs your input")).toBeInTheDocument();
    expect(screen.getByText("Which API style should I use?")).toBeInTheDocument();

    await user.click(screen.getByRole("radio", { name: /Use REST/ }));
    await user.click(screen.getByRole("button", { name: "Send answers" }));

    await waitFor(() => expect(submitSessionQuestionResponse).toHaveBeenCalledTimes(1));
    expect(submitSessionQuestionResponse).toHaveBeenCalledWith("session-1", {
      prompt_id: "ask-1",
      answers: [
        {
          question_id: "q-1",
          answer: "Use REST",
          selected_suggestion_index: 0,
          custom: false,
          custom_note: null,
        },
      ],
    });
  });

  it("surfaces fatal errors from hydrated session timelines", async () => {
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "failed", active_run_id: null }),
      history_items: [],
      active_live_session: null,
      active_run: null,
      timeline: {
        live_session_id: "failed-live",
        session_id: "session-1",
        runtime: null,
        input_enabled: true,
        wait_message: null,
        processing: null,
        session_usage: null,
        turn_usage: null,
        session_ended: true,
        fatal_error: "RuntimeError: boom",
        pending_user_questions: null,
        items: [],
        sub_agents: {},
        last_event_seq: 4,
      },
    } satisfies SessionDetailPayload);

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("RuntimeError: boom")).toBeInTheDocument();
  });

  it("does not reuse a previous active session on the blank new-session route", async () => {
    useSessionStore.setState({
      activeSessionKey: getSavedSessionKey("session-1"),
      sessionsByKey: {
        [getSavedSessionKey("session-1")]: {
          liveSessionId: "stale-live-1",
          sessionId: "session-1",
          runtime: null,
          connection: "connected",
          inputEnabled: false,
          waitMessage: null,
          processing: null,
          restoredInput: null,
          sessionUsage: null,
          turnUsage: null,
          sessionEnded: true,
          fatalError: null,
          pendingUserQuestions: null,
          queuedFollowUps: [],
          items: [],
          itemsVersion: 0,
          subAgents: {},
          lastEventSeq: 3,
        },
      },
      liveSessionIndex: { "stale-live-1": getSavedSessionKey("session-1") },
      sessionIndex: { "session-1": getSavedSessionKey("session-1") },
    });

    renderSessionRoute("/sessions");

    expect(await screen.findByText("Connection ready")).toBeInTheDocument();
    expect(screen.getByText("Composer can create true")).toBeInTheDocument();
    expect(screen.getByText("Composer live session")).toBeInTheDocument();
    expect(vi.mocked(useLiveSessionEvents)).toHaveBeenLastCalledWith(null, null, null);
  });

  it("clears the selected saved session with Ctrl+Shift+O", async () => {
    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Timeline 0")).toBeInTheDocument();

    const { event, dispatchResult } = dispatchWindowKeydown({
      key: "O",
      ctrlKey: true,
      shiftKey: true,
    });

    expect(event.defaultPrevented).toBe(true);
    expect(dispatchResult).toBe(false);

    await waitFor(() => {
      expect(screen.getByText("Composer can create true")).toBeInTheDocument();
    });
    expect(screen.getByText("Connection ready")).toBeInTheDocument();
    expect(vi.mocked(useLiveSessionEvents)).toHaveBeenLastCalledWith(null, null, null);
  });

  it("clears the selected saved session when using the sidebar new-session action", async () => {
    const user = userEvent.setup();

    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Timeline 0")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "New Session" }));

    await waitFor(() => {
      expect(screen.getByText("Composer can create true")).toBeInTheDocument();
    });
    expect(screen.getByText("Connection ready")).toBeInTheDocument();
    expect(vi.mocked(useLiveSessionEvents)).toHaveBeenLastCalledWith(null, null, null);
  });

  it("ignores non-matching new-session shortcut variants", async () => {
    renderSessionRoute("/sessions/session-1");

    expect(await screen.findByText("Run History session-1")).toBeInTheDocument();

    const ignoredShortcuts: KeyboardEventInit[] = [
      { key: "o" },
      { key: "o", ctrlKey: true },
      { key: "O", shiftKey: true },
      { key: "O", ctrlKey: true, shiftKey: true, repeat: true },
      { key: "O", ctrlKey: true, shiftKey: true, altKey: true },
      { key: "O", ctrlKey: true, shiftKey: true, metaKey: true },
    ];

    for (const shortcut of ignoredShortcuts) {
      const { event, dispatchResult } = dispatchWindowKeydown(shortcut);

      expect(event.defaultPrevented).toBe(false);
      expect(dispatchResult).toBe(true);
      expect(screen.getByText("Run History session-1")).toBeInTheDocument();
    }
  });

  it("marks direct sends pending and ignores duplicate submits", async () => {
    const user = userEvent.setup();
    let resolveSend!: (session: LiveSession) => void;
    vi.mocked(sendSessionMessage).mockImplementation(
      () =>
        new Promise<LiveSession>((resolve) => {
          resolveSend = resolve;
        }),
    );

    renderSessionRoute("/sessions/session-1");

    await user.click(await screen.findByRole("button", { name: "Submit Expanded" }));

    await waitFor(() => expect(sendSessionMessage).toHaveBeenCalledTimes(1));
    expect(screen.getByText("Composer submitting true")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Submit Expanded" }));
    expect(sendSessionMessage).toHaveBeenCalledTimes(1);

    resolveSend(
      makeLiveSession({
        live_session_id: "live-new",
        session_id: "session-1",
        last_event_seq: 3,
      }),
    );
    await waitFor(() => {
      expect(screen.getByText("Composer submitting false")).toBeInTheDocument();
    });
  });

  it("does not render a saved-session delete action in the top toolbar", async () => {
    renderSessionRoute("/sessions/session-1");

    await screen.findByText("Run History session-1");

    expect(screen.queryByRole("button", { name: "Delete session" })).not.toBeInTheDocument();
  });

  it("updates saved session titles from the sidebar", async () => {
    const user = userEvent.setup();

    renderSessionRoute("/sessions/session-1");

    await user.click(await screen.findByRole("button", { name: "Mock rename session" }));

    await waitFor(() => {
      expect(updateSession).toHaveBeenCalledWith("session-1", { title: "Renamed session" });
    });
  });

  it("renders the not-found state for missing saved sessions", async () => {
    vi.mocked(fetchSessionDetail).mockRejectedValue(
      new ApiError("Session missing from this workspace.", 404),
    );

    renderSessionRoute("/sessions/missing-session");

    expect(await screen.findByText("Session not found")).toBeInTheDocument();
    expect(screen.getByText("Session missing from this workspace.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start new session" })).toBeInTheDocument();
  });

});
