import type { UserProfile } from "../types";
import { create } from "zustand";

export type SettingsTabId =
  | "profile"
  | "todo"
  | "keep-awake"
  | "appearance"
  | "notifications"
  | "providers"
  | "prompt-enhancement"
  | "titles"
  | "prompt-suggestions"
  | "commit-messages"
  | "new-sessions"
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

type Draft = { profile: UserProfile; sourceRevision: string } | null;

type SettingsDialogStore = {
  userProfileDraft: Draft;
  setUserProfileDraft: (draft: Draft | ((current: Draft) => Draft)) => void;
  requested: boolean;
  /** Last opened tab. The Settings URL (`?tab=`) wins while Settings is open. */
  activeTab: SettingsTabId;
  /** Set until the Personal memory panel has scrolled itself into view. */
  memoryRequested: boolean;
  openSettings: () => void;
  openMemory: () => void;
  clearMemoryRequest: () => void;
  setActiveTab: (tab: SettingsTabId) => void;
  clearRequest: () => void;
};

export const useSettingsDialog = create<SettingsDialogStore>((set) => ({
  userProfileDraft: null,
  setUserProfileDraft: (draft) => set(({ userProfileDraft }) => ({
    userProfileDraft: typeof draft === "function" ? draft(userProfileDraft) : draft,
  })),
  requested: false,
  activeTab: "providers",
  memoryRequested: false,
  openSettings: () => set({ requested: true }),
  openMemory: () => set({ requested: true, activeTab: "profile", memoryRequested: true }),
  clearMemoryRequest: () => set({ memoryRequested: false }),
  setActiveTab: (activeTab) => set({ activeTab, memoryRequested: false }),
  clearRequest: () => set({ requested: false }),
}));

export function settingsUrl(tab: SettingsTabId) {
  return `/settings?tab=${tab}`;
}
