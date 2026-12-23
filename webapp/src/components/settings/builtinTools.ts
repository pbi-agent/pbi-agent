export const CORE_TOOLS = ["shell", "read_media", "sub_agent"] as const;

export const TOOL_VISIBILITY_OPTIONS = [
  { id: "shell", description: "Run local commands, including file reads and edits." },
  { id: "read_media", description: "Attach workspace images for visual inspection." },
  { id: "sub_agent", description: "Delegate work to child agents." },
  { id: "web_search", description: "Search the web with Firecrawl." },
  { id: "read_web_url", description: "Fetch web pages by URL." },
  { id: "browser_use", description: "Control your running Chrome." },
  {
    id: "computer",
    description:
      "See and control desktop apps without asking first. macOS and Windows. Limits are in Computer use.",
  },
] as const;

export type ToolName = (typeof TOOL_VISIBILITY_OPTIONS)[number]["id"];
