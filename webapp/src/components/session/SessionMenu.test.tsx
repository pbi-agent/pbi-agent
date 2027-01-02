import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ComponentProps } from "react";
import { Route, Routes, useLocation } from "react-router-dom";
import { deleteSession, forkSession, switchWorkspace, updateSession } from "../../api";
import { renderWithProviders } from "../../test/render";
import type { SessionRecord, TimelineMessageItem } from "../../types";
import { Toaster } from "../ui/sonner";
import { SessionControls } from "./SessionMenu";
import type { TranscriptControl } from "./TimelineNavigation";

vi.mock("../../api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../api")>(),
  deleteSession: vi.fn(),
  forkSession: vi.fn(),
  switchWorkspace: vi.fn(),
  updateSession: vi.fn(),
}));

const session = {
  session_id: "session-1", title: "Hosting comparison", directory: "/workspace/demo", pinned: false, worktree_path: null, status: "idle",
} as SessionRecord;

function prompt(content: string): TimelineMessageItem {
  return { kind: "message", role: "user", itemId: content, content, markdown: false };
}

function Path() {
  return <output>{useLocation().pathname}</output>;
}

function setup(props: Partial<ComponentProps<typeof SessionControls>> = {}, turns = ["Compare hosts", "Add EU hosting"]) {
  const transcript: TranscriptControl = {
    turns: turns.map((text) => ({ key: text, prompt: prompt(text), units: [] })), jump: vi.fn(), find: vi.fn(),
  };
  const user = userEvent.setup();
  const controls = (
    <SessionControls
      session={session}
      subAgent={false}
      panel={{ views: ["files"], view: null, show: vi.fn() }}
      transcriptRef={{ current: transcript }}
      focusComposer={vi.fn()}
      {...props}
    />
  );
  renderWithProviders(
    <><Routes><Route path="/sessions/:sessionId?" element={controls} /></Routes><Path /><Toaster /></>,
    { route: "/sessions/session-1" },
  );
  async function choose(name: string) {
    await user.click(screen.getByRole("button", { name: "Session actions" }));
    await user.click(await screen.findByRole("menuitem", { name }));
  }
  return { user, transcript, choose };
}

beforeEach(() => {
  vi.clearAllMocks();
});

it("has no menu until the session is saved", () => {
  setup({ session: null });
  expect(screen.getByRole("button", { name: "Open workspace panel" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Session actions" })).not.toBeInTheDocument();
});

it("keeps the menu while the workspace panel is open", () => {
  setup({ panel: { views: ["files"], view: "files", show: vi.fn() } });
  expect(screen.queryByRole("button", { name: "Open workspace panel" })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Session actions" })).toBeInTheDocument();
});

it("pins the session, and tells when that fails", async () => {
  vi.mocked(updateSession).mockRejectedValue(new Error("Database is locked"));
  const { choose } = setup();
  await choose("Pin");
  expect(updateSession).toHaveBeenCalledWith("session-1", { pinned: true }, "global");
  expect(await screen.findByText("Database is locked")).toBeInTheDocument();
});

it("offers to unpin a pinned session", async () => {
  vi.mocked(updateSession).mockResolvedValue(session);
  const { choose } = setup({ session: { ...session, pinned: true } });
  await choose("Unpin");
  expect(updateSession).toHaveBeenCalledWith("session-1", { pinned: false }, "global");
});

it("renames the session in a dialog", async () => {
  vi.mocked(updateSession).mockResolvedValue({ ...session, title: "EU hosting" });
  const { user, choose } = setup();
  await choose("Rename");
  const dialog = await screen.findByRole("dialog", { name: "Rename session" });
  const field = within(dialog).getByRole("textbox", { name: "Session title" });
  expect(field).toHaveFocus();
  expect(within(dialog).getByRole("button", { name: "Save" })).toBeDisabled();
  await user.clear(field);
  await user.type(field, " EU hosting {Enter}");
  expect(updateSession).toHaveBeenCalledWith("session-1", { title: "EU hosting" }, "global");
  await waitFor(() => expect(dialog).not.toBeInTheDocument());
});

it("forks the whole session and goes to the copy", async () => {
  vi.mocked(forkSession).mockResolvedValue({ ...session, session_id: "fork-1" });
  vi.mocked(switchWorkspace).mockResolvedValue({ bootstrap: {} } as Awaited<ReturnType<typeof switchWorkspace>>);
  const { choose } = setup();
  await choose("Fork");
  expect(forkSession).toHaveBeenCalledExactlyOnceWith("session-1", undefined, "global");
  await waitFor(() => expect(screen.getByText("/sessions/fork-1")).toBeInTheDocument());
});

it("asks before it deletes the session, then leaves it", async () => {
  vi.mocked(deleteSession).mockResolvedValue();
  const { user, choose } = setup();
  await choose("Delete");
  expect(deleteSession).not.toHaveBeenCalled();
  await user.click(await screen.findByRole("button", { name: "Delete session" }));
  expect(deleteSession).toHaveBeenCalledWith("session-1", { scope: "global", discardFiles: false });
  await waitFor(() => expect(screen.getByText("/sessions")).toBeInTheDocument());
});

it("goes to a prompt of the outline", async () => {
  const { user, transcript, choose } = setup();
  await choose("Conversation outline");
  // Without layout, a pointer on its way to the submenu counts as leaving the menu.
  (await screen.findByRole("menuitem", { name: "Add EU hosting" })).focus();
  await user.keyboard("{Enter}");
  expect(transcript.jump).toHaveBeenCalledWith("Add EU hosting");
});

it("finds, copies, prints and opens the session elsewhere", async () => {
  const open = vi.spyOn(window, "open").mockReturnValue(null);
  const print = vi.fn();
  vi.stubGlobal("print", print);
  const { transcript, choose } = setup();
  const copied = vi.spyOn(navigator.clipboard, "writeText");

  await choose("Find in chat");
  await waitFor(() => expect(transcript.find).toHaveBeenCalledOnce());
  await choose("Copy as Markdown");
  expect(await screen.findByText("Conversation copied as Markdown")).toBeInTheDocument();
  expect(copied).toHaveBeenCalledWith(expect.stringContaining("# Hosting comparison\n\n## You\n\nCompare hosts"));
  await choose("Print");
  await waitFor(() => expect(print).toHaveBeenCalledOnce());
  await choose("Open in new window");
  expect(open).toHaveBeenCalledWith(window.location.pathname, "_blank", expect.stringContaining("popup,noopener"));
  open.mockRestore();
  vi.unstubAllGlobals();
});

it("copies what was said while the menu was open", async () => {
  const { user, transcript } = setup();
  const copied = vi.spyOn(navigator.clipboard, "writeText");
  await user.click(screen.getByRole("button", { name: "Session actions" }));
  const item = await screen.findByRole("menuitem", { name: "Copy as Markdown" });
  transcript.turns = [...transcript.turns, { key: "late", prompt: prompt("One more thing"), units: [] }];
  await user.click(item);
  expect(copied).toHaveBeenCalledWith(expect.stringContaining("One more thing"));
});

it("prints in the light theme under the name of the session, then goes back", () => {
  const root = document.documentElement;
  root.dataset.theme = "prism";
  root.classList.add("dark");
  document.title = "pbi-agent";
  setup();
  window.dispatchEvent(new Event("beforeprint"));
  expect([root.dataset.theme, root.classList.contains("dark"), document.title]).toEqual(["light", false, "Hosting comparison"]);
  window.dispatchEvent(new Event("afterprint"));
  expect([root.dataset.theme, root.classList.contains("dark"), document.title]).toEqual(["prism", true, "pbi-agent"]);
});

it("leaves the session itself alone in an agent's view, and disables what needs messages", async () => {
  const { user } = setup({ subAgent: true }, []);
  await user.click(screen.getByRole("button", { name: "Session actions" }));
  expect(await screen.findByRole("menuitem", { name: "Open in new window" })).toBeInTheDocument();
  for (const name of ["Pin", "Rename", "Fork", "Delete"]) expect(screen.queryByRole("menuitem", { name })).not.toBeInTheDocument();
  for (const name of ["Conversation outline", "Find in chat", "Copy as Markdown", "Print"]) {
    expect(screen.getByRole("menuitem", { name })).toHaveAttribute("aria-disabled", "true");
  }
});
