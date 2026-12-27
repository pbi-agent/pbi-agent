import { msg } from "@/i18n";
import {
  FileDiffIcon, FolderTreeIcon, LayersIcon, ListChecksIcon, SquareTerminalIcon, type LucideIcon,
} from "lucide-react";
import { altShiftShortcut } from "../session/sessionShortcuts";
import type { PanelView } from "../session/useSessionPanels";

type PanelViewInfo = { label: string; hint: string; icon: LucideIcon; key: string };

/** Views of the workspace panel, in the order of their tabs. Each opens with Alt+Shift and its key. */
export const PANEL_VIEWS: Record<PanelView, PanelViewInfo> = {
  files: { get label() { return msg("workspace.files"); }, get hint() { return msg("workspace.workspaceFiles"); }, icon: FolderTreeIcon, key: "E" },
  changes: { get label() { return msg("workspace.changes"); }, get hint() { return msg("workspace.changedFilesAndCommits"); }, icon: FileDiffIcon, key: "C" },
  todo: { get label() { return msg("workspace.todo"); }, get hint() { return msg("workspace.todo"); }, icon: ListChecksIcon, key: "T" },
  tasks: { get label() { return msg("common.tasks"); }, get hint() { return msg("workspace.backgroundTasks"); }, icon: LayersIcon, key: "B" },
  terminal: { label: "Terminal", hint: "Terminal", icon: SquareTerminalIcon, key: "S" },
};

const VIEW_ORDER = Object.keys(PANEL_VIEWS) as PanelView[];

/** Views that make sense for a workspace. An open one stays, even when its reason goes away. */
export function availableViews({ subAgent, todo, view }: {
  /** A sub-agent has no tasks of its own. */
  subAgent: boolean;
  todo: boolean;
  view: PanelView | null;
}): PanelView[] {
  const missing: Partial<Record<PanelView, boolean>> = {
    todo: !todo && view !== "todo",
    tasks: subAgent,
  };
  return VIEW_ORDER.filter((id) => !missing[id]);
}

/** Full mode has a global key too, because the letter alone belongs to the terminal. */
export const FULL_MODE_KEY = "F";

export function panelShortcut(view: PanelView) {
  return altShiftShortcut(PANEL_VIEWS[view].key);
}
