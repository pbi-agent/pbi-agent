import { create } from "zustand";
import { altShiftShortcut } from "../session/sessionShortcuts";

export const BRANCHES_KEY = altShiftShortcut("G");

/** The name of the branch shows under the chat, and in the panel while that covers the chat. */
export type SwitcherPlace = "chat" | "panel";

type BranchSwitcherState = {
  place: SwitcherPlace | null;
  /** The new branch takes the commits that no server has. */
  moving: boolean;
  open: (place: SwitcherPlace, moving?: boolean) => void;
  close: () => void;
};

/** Whether the list of branches is open, since keys and buttons elsewhere open it too. */
export const useBranchSwitcher = create<BranchSwitcherState>()((set) => ({
  place: null,
  moving: false,
  open: (place, moving = false) => set({ place, moving }),
  close: () => set({ place: null, moving: false }),
}));
