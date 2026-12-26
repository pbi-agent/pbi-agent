import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { ChangeGrouping } from "./changeGroups";

export const EXPLORER_WIDTH = { default: 232, min: 160, max: 480 };

type Preferences = {
  /** Width of the panel next to the chat, in percent. */
  width: number;
  explorerOpen: boolean;
  explorerWidth: number;
  wrap: boolean;
  /** Both versions side by side. Null follows the room there is. */
  split: boolean | null;
  /** How changed files are listed. */
  grouping: ChangeGrouping;
  /** Per workspace and path, the version of a changed file that was marked as viewed. */
  viewed: Record<string, Record<string, string>>;
  /** Files opened per workspace, latest first. */
  recent: Record<string, string[]>;
};

type PanelPreferences = Preferences & {
  set: (next: Partial<Preferences>) => void;
  setViewed: (workspace: string, path: string, version: string | null) => void;
  remember: (workspace: string, path: string) => void;
};

const MAX_RECENT = 8;

export const DEFAULT_PREFERENCES: Preferences = {
  width: 50,
  explorerOpen: true,
  explorerWidth: EXPLORER_WIDTH.default,
  wrap: true,
  split: null,
  grouping: "folders",
  viewed: {},
  recent: {},
};

/** How the workspace panel was left, remembered across reloads. */
export const usePanelPreferences = create<PanelPreferences>()(
  persist(
    (set) => ({
      ...DEFAULT_PREFERENCES,
      set: (next) => set(next),
      setViewed: (workspace, path, version) => set(({ viewed }) => {
        const files = { ...viewed[workspace] };
        if (version === null) delete files[path];
        else files[path] = version;
        return { viewed: { ...viewed, [workspace]: files } };
      }),
      remember: (workspace, path) => set(({ recent }) => {
        const files = recent[workspace] ?? [];
        if (files[0] === path) return {};
        return { recent: { ...recent, [workspace]: [path, ...files.filter((item) => item !== path)].slice(0, MAX_RECENT) } };
      }),
    }),
    { name: "pbi-agent.workspace-panel", version: 1 },
  ),
);
