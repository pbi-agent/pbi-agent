import {
  FileDiffIcon, FolderTreeIcon, LayersIcon, ListChecksIcon, SquareTerminalIcon, type LucideIcon,
} from "lucide-react";
import { altShiftShortcut } from "../session/sessionShortcuts";
import type { PanelView } from "../session/useSessionPanels";

type PanelViewInfo = { label: string; hint: string; icon: LucideIcon; key: string };

/** Views of the workspace panel, in the order of their tabs. Each opens with Alt+Shift and its key. */
export const PANEL_VIEWS: Record<PanelView, PanelViewInfo> = {
  files: { label: "Files", hint: "Workspace files", icon: FolderTreeIcon, key: "E" },
  changes: { label: "Changes", hint: "Changed files", icon: FileDiffIcon, key: "C" },
  todo: { label: "Todo", hint: "Todo", icon: ListChecksIcon, key: "T" },
  tasks: { label: "Tasks", hint: "Background tasks", icon: LayersIcon, key: "B" },
  terminal: { label: "Terminal", hint: "Terminal", icon: SquareTerminalIcon, key: "S" },
};

const VIEW_ORDER = Object.keys(PANEL_VIEWS) as PanelView[];

/** Views that make sense for a workspace. An open one stays, even when its reason goes away. */
export function availableViews({ subAgent, git, todo, view }: {
  /** A sub-agent has no tasks of its own. */
  subAgent: boolean;
  git: boolean;
  todo: boolean;
  view: PanelView | null;
}): PanelView[] {
  const missing: Partial<Record<PanelView, boolean>> = {
    changes: !git && view !== "changes",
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
