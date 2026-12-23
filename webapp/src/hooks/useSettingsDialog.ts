import { create } from "zustand";

export type SettingsTabId =
  | "profile"
  | "appearance"
  | "notifications"
  | "providers"
  | "prompt-enhancement"
  | "speech"
  | "model-profiles"
  | "kits"
  | "skills"
  | "channels"
  | "commands"
  | "agents"
  | "hooks"
  | "computer"
  | "maintenance";

type SettingsDialogStore = {
  open: boolean;
  activeTab: SettingsTabId;
  /** Set until the Personal memory panel has scrolled itself into view. */
  memoryRequested: boolean;
  openSettings: () => void;
  openMemory: () => void;
  clearMemoryRequest: () => void;
  setActiveTab: (tab: SettingsTabId) => void;
  closeSettings: () => void;
};

export const useSettingsDialog = create<SettingsDialogStore>((set) => ({
  open: false,
  activeTab: "providers",
  memoryRequested: false,
  openSettings: () => set({ open: true }),
  openMemory: () => set({ open: true, activeTab: "profile", memoryRequested: true }),
  clearMemoryRequest: () => set({ memoryRequested: false }),
  setActiveTab: (activeTab) => set({ activeTab, memoryRequested: false }),
  closeSettings: () => set({ open: false, memoryRequested: false }),
}));
