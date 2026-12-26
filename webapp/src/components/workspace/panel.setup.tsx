import { fireEvent, screen } from "@testing-library/react";
import type { ReactElement } from "react";
import { vi } from "vitest";
import { renderWithProviders } from "../../test/render";
import type { GitHistory, WorkspaceFileDiffPayload, WorkspaceFileTreeItem, WorkspaceFileTreePayload } from "../../types";
import { PanelKeys } from "./panelKeys";
import { DEFAULT_PREFERENCES, usePanelPreferences } from "./panelPreferences";
import { usePanelKeyboard } from "./usePanelKeyboard";

/** Stands in for the frame of the panel: it hands keys to the view inside. */
function PanelFrame({ children }: { children: ReactElement }) {
  const keys = usePanelKeyboard({ full: false, onBack: vi.fn(), keys: {} });
  return <aside data-workspace-panel="beside"><PanelKeys value={keys}>{children}</PanelKeys></aside>;
}

export function renderInPanel(view: ReactElement) {
  usePanelPreferences.setState(DEFAULT_PREFERENCES);
  const result = renderWithProviders(<PanelFrame>{view}</PanelFrame>);
  return { ...result, update: (next: ReactElement) => result.rerender(<PanelFrame>{next}</PanelFrame>) };
}

/** Presses a key somewhere in the panel, outside of its text fields. */
export function pressInPanel(key: string, init: KeyboardEventInit = {}) {
  const panel = document.querySelector("[data-workspace-panel]");
  if (!panel) throw new Error("Expected the panel to be rendered");
  fireEvent.keyDown(panel, { key, ...init });
}

export function treePayload(items: WorkspaceFileTreeItem[], extra: Partial<WorkspaceFileTreePayload> = {}): WorkspaceFileTreePayload {
  return {
    items,
    scan_status: "ready",
    is_stale: false,
    file_count: items.length,
    index_generation: "test-generation",
    index_revision: 1,
    truncated: false,
    search_approximated: false,
    error: null,
    git_repository: true,
    git_status_version: "v1",
    git_status_error: null,
    ...extra,
  };
}

export function gitHistory(extra: Partial<GitHistory> = {}): GitHistory {
  return {
    is_repository: true, has_server: false, commits: [], pending: null, undo: null, can_take_back: false, writes_messages: true,
    sync: { branch: "main", remote: null, ahead: 0, behind: 0, main: "main", main_behind: 0 }, ...extra,
  };
}

export function diffPayload(path: string, hunks: string, extra: Partial<WorkspaceFileDiffPayload> = {}): WorkspaceFileDiffPayload {
  return { path, diff: `diff --git a/${path} b/${path}\n--- a/${path}\n+++ b/${path}\n${hunks}`, complete: true, error: null, ...extra };
}

export function shownLines(root: ParentNode = document): string[] {
  return [...root.querySelectorAll("[data-line] code")].map((code) => code.textContent ?? "");
}

export function findDocument(): Promise<HTMLElement> {
  return screen.findByRole("region", { name: "File preview" });
}
