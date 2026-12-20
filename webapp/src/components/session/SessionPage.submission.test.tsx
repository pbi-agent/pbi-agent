import {
  setupSessionPage,
  composerFocusMock,
  makeLiveSession,
  makeSessionRecord,
  renderSessionRoute,
} from "./SessionPage.setup";
import userEvent from "@testing-library/user-event";
import { act, screen, waitFor } from "@testing-library/react";
import {
  createSession,
  expandSessionInput,
  fetchSessionDetail,
  runSessionShellCommand,
  sendSessionMessage,
  uploadSavedSessionImages,
} from "../../api";
import { getSavedSessionKey, useSessionStore } from "../../store";
import type { SessionDetailPayload } from "../../types";

describe("SessionPage", () => {
  setupSessionPage();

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
});
