import {
  setupSessionPage,
  makeLiveSession,
  makeUsage,
  makeSessionRecord,
  renderSessionRoute,
} from "./SessionPage.setup";
import userEvent from "@testing-library/user-event";
import { screen, waitFor } from "@testing-library/react";
import { useLiveSessionEvents } from "../../hooks/useLiveSessionEvents";
import { fetchSessionDetail, sendSessionMessage } from "../../api";
import { createEmptySessionState, getSavedSessionKey, useSessionStore } from "../../store";
import type { SessionDetailPayload } from "../../types";

describe("SessionPage", () => {
  setupSessionPage();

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
});
