import { msg } from "@/i18n";
export const CORE_TOOLS = ["shell", "read_media", "sub_agent"] as const;

export const TOOL_VISIBILITY_OPTIONS = [
  { id: "shell", get description() { return msg("settings.runLocalCommandsIncludingFileReadsAnd"); } },
  { id: "read_media", get description() { return msg("settings.attachWorkspaceImagesForVisualInspection"); } },
  { id: "sub_agent", get description() { return msg("settings.delegateWorkToChildAgents"); } },
  { id: "web_search", get description() { return msg("settings.searchTheWebWithFirecrawl"); } },
  { id: "read_web_url", get description() { return msg("settings.fetchWebPagesByURL"); } },
  { id: "browser_use", get description() { return msg("settings.controlYourRunningChrome"); } },
  {
    id: "computer",
    get description() { return msg("settings.seeAndControlDesktopAppsWithoutAsking"); },
  },
] as const;

export type ToolName = (typeof TOOL_VISIBILITY_OPTIONS)[number]["id"];
