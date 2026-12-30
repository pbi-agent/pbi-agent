import {
  setupSessionPage,
  sessionTimelineMock,
  latestSessionTimelineProps,
  latestUsageBarProps,
  findRunSettings,
  getStatusLine,
  openRunSettings,
  makeBootstrap,
  makeConfigBootstrap,
  makeLiveSession,
  makeUsage,
  makeSessionRecord,
  mockSessionDetailWithUsage,
  renderSessionRoute,
  dispatchWindowKeydown,
} from "./SessionPage.setup";
import userEvent from "@testing-library/user-event";
import { act, screen, waitFor, within } from "@testing-library/react";
import {
  enhancePrompt,
  fetchBootstrap,
  fetchConfigBootstrap,
  fetchLocalSttStatus,
  fetchSessionDetail,
  interruptSessionToolCall,
  runSessionShellCommand,
  sendSessionMessage,
  transcribeSttAudio,
} from "../../api";
import { createEmptySessionState, getSavedSessionKey, useSessionStore } from "../../store";
import type { SessionDetailPayload } from "../../types";

describe("SessionPage", () => {
  setupSessionPage();

  it("keeps only main-session user inputs in composer history, excluding background results", async () => {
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
          {
            kind: "message",
            itemId: "background-result",
            role: "user",
            content: '<background_task_result task_id="bg-1">\ncompleted\n</background_task_result>',
            markdown: false,
          },
        ],
        sub_agents: { "sub-1": { title: "Researcher", status: "completed" } },
        last_event_seq: 6,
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

  it("names the sandbox workspace in the status line", async () => {
    vi.mocked(fetchBootstrap).mockResolvedValue({
      ...makeBootstrap(),
      workspace_root: "/workspace/d0918d973e2e241d",
      workspace_key: "/Users/ada/project",
      workspace_display_path: "/Users/ada/project",
      is_sandbox: true,
    });

    renderSessionRoute("/sessions/session-1");

    const statusLine = getStatusLine();
    const workspace = await within(statusLine).findByRole("button", { name: "Workspace: Sandbox: project" });
    expect(workspace).toHaveAttribute("title", "/Users/ada/project");
    expect(statusLine).not.toHaveTextContent("d0918d973e2e241d");
  });

  it("keeps only tool history in the run settings menu", async () => {
    const user = userEvent.setup();
    renderSessionRoute("/sessions/session-1");
    const settings = await findRunSettings();
    const menu = await openRunSettings(user);
    expect(within(menu).queryByText("Interactive mode")).not.toBeInTheDocument();
    const toolHistory = within(menu).getByRole("menuitemcheckbox", { name: "Tool history" });
    expect(toolHistory).toHaveAttribute("aria-keyshortcuts", "Alt+Shift+H");
    expect(toolHistory).not.toBeChecked();
    await user.click(toolHistory);
    expect(menu).toBeVisible();
    expect(toolHistory).toBeChecked();
    await user.keyboard("{Escape}");
    expect(settings).toHaveAccessibleDescription("Interactive mode on. Tool history on.");
    expect(settings.querySelectorAll("[data-behavior]")).toHaveLength(2);
  });

  it("remembers interactive mode across remounts after Shift+Tab", async () => {
    const key = "pbi-agent.interactive-mode";
    window.localStorage.setItem(key, "false");
    const firstMount = renderSessionRoute("/sessions/session-1");
    expect(await findRunSettings()).toHaveAccessibleDescription(/^Interactive mode off/);
    expect(screen.getByText("Composer interactive false")).toBeInTheDocument();
    const { event, dispatchResult } = dispatchWindowKeydown({ key: "Tab", shiftKey: true });
    expect(event.defaultPrevented).toBe(true);
    expect(dispatchResult).toBe(false);
    expect(window.localStorage.getItem(key)).toBe("true");
    firstMount.unmount();

    renderSessionRoute("/sessions/session-1");
    expect(await findRunSettings()).toHaveAccessibleDescription(/^Interactive mode on/);
    expect(screen.getByText("Composer interactive true")).toBeInTheDocument();
  });

  it("ignores non-matching interactive mode shortcut variants", async () => {
    window.localStorage.setItem("pbi-agent.interactive-mode", "false");
    renderSessionRoute("/sessions/session-1");
    const settings = await findRunSettings();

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
      expect(settings).toHaveAccessibleDescription(/^Interactive mode off/);
      expect(screen.getByText("Composer interactive false")).toBeInTheDocument();
    }
  });

  it("toggles tool history with Alt+Shift+H on main session routes", async () => {
    renderSessionRoute("/sessions/session-1");
    const settings = await findRunSettings();
    expect(settings).toHaveAccessibleDescription(/Tool history off\.$/);

    for (const [state, saved] of [["on", "true"], ["off", "false"]]) {
      const { event, dispatchResult } = dispatchWindowKeydown({
        key: "h",
        code: "KeyH",
        altKey: true,
        shiftKey: true,
      });
      expect(event.defaultPrevented).toBe(true);
      expect(dispatchResult).toBe(false);
      await waitFor(() => {
        expect(settings).toHaveAccessibleDescription(new RegExp(`Tool history ${state}\\.$`));
        expect(window.localStorage.getItem("pbi-agent.include-tool-history")).toBe(saved);
      });
    }
  });

  it("ignores non-matching tool history shortcut variants", async () => {
    renderSessionRoute("/sessions/session-1");
    const settings = await findRunSettings();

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
      expect(settings).toHaveAccessibleDescription(/Tool history off\.$/);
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
    const settings = await findRunSettings();
    expect(settings).toBeDisabled();
    expect(settings).not.toHaveAccessibleDescription();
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
    expect(screen.getByRole("link", { name: "Back to main session" })).toHaveAttribute(
      "href",
      "/sessions/session-1",
    );
  });

  it("steers the latest running call in a dedicated sub-agent view", async () => {
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ status: "running", active_run_id: "live-new" }),
      history_items: [], active_run: null,
      active_live_session: makeLiveSession({ live_session_id: "live-new", session_id: "session-1" }),
      timeline: {
        live_session_id: "live-new", session_id: "session-1", input_enabled: true,
        runtime: null, wait_message: null, processing: null, session_usage: null, turn_usage: null,
        session_ended: false, fatal_error: null, pending_user_questions: null,
        items: [], last_event_seq: 2,
        queued_follow_ups: [null, "sa_abc.two", "sa_other.one"].map((id) => ({
          id: id ?? "parent", text: id ?? "parent", sub_agent_id: id, delivery: "checkpoint" as const,
          file_paths: [], image_attachments: [], image_count: 0, failed: false, created_at: "2026-12-30",
        })),
        sub_agents: {
          "sa_abc.one": { title: "Researcher", status: "completed" },
          "sa_abc.two": { title: "Researcher", status: "running" },
          "sa_other.one": { title: "Reviewer", status: "running" },
        },
      },
    });
    renderSessionRoute("/sessions/session-1/sub-agents/sa_abc");
    expect(await screen.findByText("Composer can queue true")).toBeInTheDocument();
    expect(screen.getByText("Composer queue sa_abc.two")).toBeInTheDocument();
    const footer = within(screen.getByTestId("composer-footer"));
    expect(footer.getByText("Run History")).toBeInTheDocument();
    expect(footer.getByRole("button", { name: /^Model profile/ })).toBeDisabled();
    const status = within(getStatusLine());
    expect(status.getByText("demo")).toBeInTheDocument();
    expect(status.queryByRole("button", { name: "Workspace: demo" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByText("Submit Expanded"));
    await waitFor(() => expect(sendSessionMessage).toHaveBeenCalledWith("session-1", expect.objectContaining({
      sub_agent_id: "sa_abc.two", follow_up_delivery: "checkpoint",
    })));
    expect(useSessionStore.getState().sessionsByKey[getSavedSessionKey("session-1")].inputEnabled).toBe(true);
    expect(screen.queryByLabelText("Interrupt current run")).not.toBeInTheDocument();
  });

  it("stops a shell in the call that owns it when the route names the conversation", async () => {
    const shell = (subAgentId: string, callId: string) => ({
      kind: "tool_group" as const,
      itemId: `${subAgentId}-tools`,
      label: "Running 1 local tool",
      items: [{ text: "shell", metadata: { tool_name: "shell", call_id: callId } }],
      subAgentId,
    });
    useSessionStore.setState((state) => ({
      ...state,
      sessionIndex: { "session-1": getSavedSessionKey("session-1") },
      sessionsByKey: {
        [getSavedSessionKey("session-1")]: {
          ...createEmptySessionState(),
          key: getSavedSessionKey("session-1"),
          sessionId: "session-1",
          connection: "connected",
          items: [shell("sa_abc.one", "call-1"), shell("sa_abc.two", "call-2"), shell("sa_other.one", "call-2")],
          subAgents: {
            "sa_abc.one": { title: "Researcher", status: "completed" },
            "sa_abc.two": { title: "Researcher", status: "running" },
          },
          itemsVersion: 1,
        },
      },
    }));

    renderSessionRoute("/sessions/session-1/sub-agents/sa_abc");

    await screen.findByText("Timeline 2");
    act(() => {
      (latestSessionTimelineProps().onInterruptShellTool as (callId: string) => void)("call-2");
    });
    await waitFor(() => {
      expect(interruptSessionToolCall).toHaveBeenCalledWith("session-1", "call-2", "sa_abc.two");
    });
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
});
