import {
  setupSessionPage,
  latestSessionTimelineProps,
  makeBootstrap,
  makeConfigBootstrap,
  makeLiveSession,
  makeSessionRecord,
  renderSessionRoute,
  dispatchWindowKeydown,
} from "./SessionPage.setup";
import userEvent from "@testing-library/user-event";
import { act, screen, waitFor, within } from "@testing-library/react";
import { useLiveSessionEvents } from "../../hooks/useLiveSessionEvents";
import {
  ApiError,
  fetchConfigBootstrap,
  fetchSessionDetail,
  fetchSessions,
  switchWorkspace,
  interruptSession,
  interruptSessionToolCall,
  sendSessionMessage,
  setActiveModelProfile,
  setSessionProfile,
  submitSessionQuestionResponse,
  updateSession,
} from "../../api";
import { getSavedSessionKey, useSessionStore } from "../../store";
import type { LiveSession, SessionDetailPayload } from "../../types";

describe("SessionPage", () => {
  setupSessionPage();

  it.each(["Model profile: Analysis", "Workspace: demo"])("keeps %s mounted and open across tool results", async (name) => {
    const user = userEvent.setup();
    renderSessionRoute("/sessions/session-1");
    const trigger = await screen.findByRole("button", { name });
    const key = getSavedSessionKey("session-1");
    const result = (version: number) => act(() => {
      useSessionStore.setState(({ sessionsByKey }) => ({
        sessionsByKey: {
          ...sessionsByKey,
          [key]: {
            ...sessionsByKey[key], itemsVersion: version,
            items: [{ kind: "tool_group", itemId: `tool-${version}`, label: "Shell", status: "completed", items: [] }],
          },
        },
      }));
    });
    result(1);
    expect(screen.getByRole("button", { name })).toBe(trigger);
    await user.click(trigger);
    const menu = await screen.findByRole("menu");
    result(2);
    expect(screen.getByRole("menu")).toBe(menu);
    expect(trigger).toHaveAttribute("aria-expanded", "true");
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
          turn_run_id: "run-for-answer",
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
    expect(state?.items[1]).toMatchObject({ turnRunId: "run-for-answer" });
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

  it.each(["questions", "form", "Approve", "Deny"])("submits hydrated pending %s through the saved-session endpoint", async (kind) => {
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
        pending_user_questions: kind === "Approve" || kind === "Deny" ? {
          prompt_id: "permission-1",
          questions: [],
          form: {
            title: "Allow browser_use for this session?",
            fields: [{ id: "access", kind: "single", label: "Control signed-in pages?", options: ["Block", "Allow"] }],
          },
        } : kind === "form" ? {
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

    if (kind === "Approve" || kind === "Deny") {
      const card = within(await screen.findByRole("group", { name: "Allow browser_use for this session?" }));
      expect(card.getByText("Control signed-in pages?")).toBeInTheDocument();
      expect(screen.queryByRole("form", { name: "Assistant form" })).not.toBeInTheDocument();
      const button = card.getByRole("button", { name: kind });
      let fail!: (reason: Error) => void;
      vi.mocked(submitSessionQuestionResponse).mockImplementationOnce(() => new Promise((_, reject) => { fail = reject; }));
      await user.click(button);
      expect(card.getByRole("button", { name: "Approve" })).toBeDisabled();
      expect(card.getByRole("button", { name: "Deny" })).toBeDisabled();
      fail(new Error("Try again"));
      expect(await card.findByRole("alert")).toHaveTextContent("Try again");
      await user.click(button);
      await waitFor(() => expect(submitSessionQuestionResponse).toHaveBeenCalledTimes(2));
      expect(submitSessionQuestionResponse).toHaveBeenLastCalledWith("session-1", {
        prompt_id: "permission-1", answers: [],
        form_response: { status: "submitted", values: { access: kind === "Approve" ? "Allow" : "Block" } },
      });
      return;
    }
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

    expect(await screen.findByText("Composer can create true")).toBeInTheDocument();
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

  it("updates saved session titles from the menu of the chat", async () => {
    const user = userEvent.setup();

    renderSessionRoute("/sessions/session-1");

    await user.click(await screen.findByRole("button", { name: "Session actions" }));
    await user.click(await screen.findByRole("menuitem", { name: "Rename" }));
    const field = await screen.findByRole("textbox", { name: "Session title" });
    await user.clear(field);
    await user.type(field, "Renamed session{Enter}");

    await waitFor(() => {
      expect(updateSession).toHaveBeenCalledWith("session-1", { title: "Renamed session" }, "global");
    });
  });

  it("opens a foreign session from a direct sidebar link in another tab", async () => {
    vi.mocked(fetchSessionDetail).mockRejectedValueOnce(new ApiError("Not found", 404));
    vi.mocked(fetchSessions).mockResolvedValue([makeSessionRecord({ directory: "/other" })]);
    vi.mocked(switchWorkspace).mockResolvedValue({ bootstrap: makeBootstrap({ workspace_key: "/other" }) });
    renderSessionRoute("/sessions/session-1");
    await waitFor(() => expect(switchWorkspace).toHaveBeenCalledWith("/other"));
    await waitFor(() => expect(vi.mocked(fetchSessionDetail).mock.calls.length).toBeGreaterThan(1));
    expect(switchWorkspace).toHaveBeenCalledTimes(1);
    expect(screen.queryByText("Session not found")).not.toBeInTheDocument();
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
