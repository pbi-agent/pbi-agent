import { msg } from "@/i18n";
import type { TimelineItem, TimelineThinkingItem, TimelineToolGroupEntry, TimelineToolGroupItem } from "../../types";
import { executionStatus } from "./ExecutionTrace";
import { type ToolImage } from "./ToolImageGallery";
import { type CountSummaryItem } from "./WorkingSummary";
import { browserSummary } from "./browserWork";
import { parseBackgroundResult, type BackgroundResultInfo, type WorkItem } from "./timelineUnits";
import { isKnownTool, todoPresentation } from "./toolIcons";
import { toolItemStatus } from "./toolStatus";
import { objectValue, stringValue, toolArguments } from "./toolValues";

function normalizeToolNameCandidate(value: string | undefined): string | undefined {
  if (!value) return undefined;
  return value.trim().toLowerCase().replace(/[\s-]+/g, "_");
}

function toolNameFromClasses(classes: string | undefined): string | undefined {
  if (!classes) return undefined;
  for (const className of classes.split(/\s+/)) {
    if (!className.startsWith("tool-call-")) continue;
    const toolName = normalizeToolNameCandidate(className.slice("tool-call-".length));
    if (toolName) return toolName;
  }
  return undefined;
}

function toolNameFromText(text: string): string | undefined {
  return normalizeToolNameCandidate(text.match(/[A-Za-z][\w-]*/)?.[0]);
}

function knownToolName(value: string | undefined): string | undefined {
  return value && isKnownTool(value) ? value : undefined;
}

function toolNameFor(entry: TimelineToolGroupEntry, groupLabel: string) {
  const metadataToolName = stringValue(entry.metadata?.tool_name);
  if (metadataToolName) return normalizeToolNameCandidate(metadataToolName) ?? metadataToolName;
  return (
    knownToolName(toolNameFromClasses(entry.classes))
    ?? knownToolName(normalizeToolNameCandidate(groupLabel))
    ?? knownToolName(toolNameFromText(entry.text))
    ?? groupLabel
  );
}

function friendlyToolName(toolName: string, translate = msg) {
  const labels: Record<string, string> = {
    todo: translate("workspace.todo"),
    computer: translate("session.desktop"),
    interact: translate("session.interact"),
    ask_form: translate("session.askForm"),
    ask_user: translate("session.askUser"),
    browser_use: translate("common.browser"),
    read_media: translate("session.readMedia"),
    read_web_url: translate("session.readWebpage"),
    shell: translate("common.command"),
    sub_agent: translate("session.askAgent"),
    web_search: translate("session.searchWeb"),
  };
  const normalizedToolName = normalizeToolNameCandidate(toolName);
  return (normalizedToolName ? labels[normalizedToolName] : undefined) ?? labels[toolName] ?? (
    toolName
      .split("_")
      .filter(Boolean)
      .map((part) => part[0]?.toUpperCase() + part.slice(1))
      .join(" ")
  );
}

type ToolCategory = "read" | "search" | "browser" | "shell" | "desktop" | "sub-agent" | "question" | "todo" | "other";

function categorizeTool(toolName: string): ToolCategory {
  if (["read_media", "read_web_url"].includes(toolName)) return "read";
  if (toolName === "web_search") return "search";
  if (toolName === "browser_use") return "browser";
  if (toolName === "shell") return "shell";
  if (toolName === "todo") return "todo";
  if (toolName === "computer") return "desktop";
  if (toolName === "sub_agent") return "sub-agent";
  if (toolName === "ask_user" || toolName === "ask_form") return "question";
  return "other";
}

function categoryCountItems(counts: Map<ToolCategory, number>, translate = msg): CountSummaryItem[] {
  const labels: Record<ToolCategory, { singular: string; plural: string }> = {
    read: { singular: translate("shared.read"), plural: translate("shared.reads") },
    search: { singular: translate("shared.search"), plural: translate("shared.searches") },
    browser: { singular: translate("session.browserAction"), plural: translate("session.browserActions") },
    shell: { singular: "shell", plural: "shells" },
    desktop: { singular: translate("session.desktopStep"), plural: translate("session.desktopSteps") },
    "sub-agent": { singular: "agent", plural: "agents" },
    question: { singular: "question", plural: "questions" },
    todo: { singular: translate("session.todoCall"), plural: translate("session.todoCalls") },
    other: { singular: translate("shared.other"), plural: translate("shared.others") },
  };
  return (["read", "search", "browser", "shell", "desktop", "sub-agent", "question", "todo", "other"] as ToolCategory[]).map((category) => ({
    key: category,
    count: counts.get(category) ?? 0,
    singular: labels[category].singular,
    plural: labels[category].plural,
  }));
}

function toolEntriesForGroup(item: TimelineToolGroupItem, translate = msg): ToolListEntry[] {
  return item.items.map((entry, index) => {
    const label = toolNameFor(entry, item.label);
    const status = toolItemStatus(entry) ?? item.status ?? null;
    const category = categorizeTool(label);
    return {
      key: `${item.itemId}-${index}`,
      itemId: item.itemId,
      source: item,
      label,
      displayLabel: friendlyToolName(label, translate),
      entry,
      category,
      status,
    };
  });
}

export function backgroundStatus(status: string) {
  if (/^exit 0\b/.test(status)) return "completed";
  if (/^(exit -?\d+|killed|timeout|failed)\b/.test(status)) return "failed";
  return executionStatus(status);
}

export function workRunCountItems(items: WorkItem[], showSubAgentCards: boolean, translate = msg): CountSummaryItem[] {
  let thinkingCount = 0;
  let backgroundCount = 0;
  let failureCount = 0;
  const categoryCounts = new Map<ToolCategory, number>();
  const subAgentIds = new Set<string>();

  for (const item of items) {
    if (showSubAgentCards && item.subAgentId) {
      subAgentIds.add(item.subAgentId);
      continue;
    }
    if (item.kind === "thinking") {
      thinkingCount += 1;
      continue;
    }
    const background = parseBackgroundResult(item);
    if (background) {
      if (backgroundStatus(background.status) === "failed") failureCount += 1;
      backgroundCount += 1;
      continue;
    }
    if (item.kind !== "tool_group") continue;
    for (const entry of toolEntriesForGroup(item, translate)) {
      if (entry.status === "failed") failureCount += 1;
      categoryCounts.set(entry.category, (categoryCounts.get(entry.category) ?? 0) + 1);
    }
  }

  if (showSubAgentCards) {
    categoryCounts.set("sub-agent", (categoryCounts.get("sub-agent") ?? 0) + subAgentIds.size);
  }

  return [
    { key: "failed", count: failureCount, singular: translate("shared.failed"), plural: translate("shared.failures") },
    { key: "thought", count: thinkingCount, singular: translate("shared.thought"), plural: translate("shared.thoughts") },
    ...categoryCountItems(categoryCounts, translate),
    {
      key: "background",
      count: backgroundCount,
      singular: translate("session.backgroundResult"),
      plural: translate("session.backgroundResults"),
    },
  ];
}

export type ToolListEntry = {
  key: string;
  itemId: string;
  /** Carries the timestamps; calls that ran in parallel share them. */
  source: TimelineItem;
  label: string;
  displayLabel: string;
  entry: TimelineToolGroupEntry;
  category: ToolCategory;
  status: string | null;
};

export type WorkingGroup =
  | { kind: "thinking"; key: string; items: TimelineThinkingItem[] }
  | { kind: "tool"; key: string; entry: ToolListEntry }
  | { kind: "background"; key: string; itemId: string; info: BackgroundResultInfo }
  | { kind: "sub_agent"; key: string; subAgentId: string; items: WorkItem[]; running: boolean };

export function buildWorkingGroups(items: WorkItem[], showSubAgentCards: boolean, translate = msg): WorkingGroup[] {
  const groups: WorkingGroup[] = [];
  let thinkingBuffer: TimelineThinkingItem[] = [];
  let subAgentBufferId: string | null = null;
  let subAgentBufferItems: WorkItem[] = [];
  let subAgentBufferRunning = false;
  const subAgentGroups = new Map<
    string,
    Extract<WorkingGroup, { kind: "sub_agent" }>
  >();

  const flushThinking = () => {
    if (thinkingBuffer.length === 0) return;
    groups.push({ kind: "thinking", key: `thinking-${thinkingBuffer[0].itemId}`, items: thinkingBuffer });
    thinkingBuffer = [];
  };
  const flushSubAgent = () => {
    if (!subAgentBufferId || subAgentBufferItems.length === 0) return;
    const group: Extract<WorkingGroup, { kind: "sub_agent" }> = {
      kind: "sub_agent",
      key: `sub-agent-${subAgentBufferId}-${subAgentBufferItems[0].itemId}`,
      subAgentId: subAgentBufferId,
      items: subAgentBufferItems,
      running: subAgentBufferRunning,
    };
    groups.push(group);
    subAgentGroups.set(subAgentBufferId, group);
    subAgentBufferId = null;
    subAgentBufferItems = [];
    subAgentBufferRunning = false;
  };

  for (const item of items) {
    if (showSubAgentCards && item.subAgentId) {
      flushThinking();
      const running = item.kind === "tool_group" && item.status === "running";
      const existingGroup = subAgentGroups.get(item.subAgentId);
      if (existingGroup) {
        existingGroup.items = [...existingGroup.items, item];
        existingGroup.running = existingGroup.running || running;
        continue;
      }
      if (subAgentBufferId === item.subAgentId) {
        subAgentBufferItems = [...subAgentBufferItems, item];
        subAgentBufferRunning = subAgentBufferRunning || running;
      } else {
        flushSubAgent();
        subAgentBufferId = item.subAgentId;
        subAgentBufferItems = [item];
        subAgentBufferRunning = running;
      }
      continue;
    }
    flushSubAgent();
    if (item.kind === "thinking") {
      thinkingBuffer.push(item);
      continue;
    }
    if (item.kind === "message") {
      const info = parseBackgroundResult(item);
      if (info) {
        flushThinking();
        groups.push({ kind: "background", key: `background-${item.itemId}`, itemId: item.itemId, info });
      }
      continue;
    }
    flushThinking();
    groups.push(...toolEntriesForGroup(item, translate).map((entry) => ({
      kind: "tool" as const,
      key: `tool-${entry.key}`,
      entry,
    })));
  }
  flushSubAgent();
  flushThinking();
  return groups;
}

/** The first line of the reasoning, which models often write as a short bold title. */
export function thinkingHeadline(items: readonly TimelineThinkingItem[]): string {
  const line = items.at(-1)?.content.split("\n").find((text) => text.trim()) ?? "";
  return line.replace(/[*_`#]+/g, "").trim();
}

function interactStatus(entry: ToolListEntry): string | undefined {
  const metadata = entry.entry.metadata;
  if (normalizeToolNameCandidate(entry.label) !== "interact") return undefined;
  const args = toolArguments(metadata?.arguments);
  if (args?.help) return msg("session.readingComponentHelp");
  const report = args?.mode === "display";
  if (entry.status === "running") return report ? msg("session.preparingReport") : msg("session.waitingForYourAnswer");
  if (entry.status === "failed") return report ? msg("session.reportFailed") : msg("session.questionFailed");
  if (report) return msg("session.reportShown");
  return objectValue(metadata?.result)?.status === "cancelled" ? msg("session.questionCancelled") : msg("session.questionAnswered");
}

/** Why the agent made the call, when it said so. */
function toolIntent(entry: ToolListEntry): string | null {
  const args = toolArguments(entry.entry.metadata?.arguments);
  if (entry.label === "todo") return todoPresentation(args).label;
  return (stringValue(entry.entry.metadata?.intent) ?? stringValue(args?.intent))?.trim() || null;
}

/** Whether the text of a step says enough without the name of its tool. */
export function speaksForItself(entry: ToolListEntry): boolean {
  return entry.label === "shell" || interactStatus(entry) !== undefined || toolIntent(entry) !== null;
}

export function toolSubtitle(entry: ToolListEntry) {
  const interaction = interactStatus(entry);
  if (interaction) return interaction;
  if (entry.label === "browser_use") return browserSummary(entry.entry.metadata);
  const args = objectValue(entry.entry.metadata?.arguments);
  const task = entry.label === "sub_agent" && stringValue(args?.task)?.trim();
  return task || toolIntent(entry) || toolTarget(entry, args);
}

function toolTarget(entry: ToolListEntry, args: Record<string, unknown> | undefined) {
  const result = objectValue(entry.entry.metadata?.result);
  return (
    stringValue(entry.entry.metadata?.path)
    ?? stringValue(result?.path)
    ?? stringValue(args?.path)
    ?? stringValue(args?.pattern)
    ?? stringValue(entry.entry.metadata?.command)
    ?? stringValue(args?.command)
    ?? stringValue(result?.url)
    ?? stringValue(args?.url)
    ?? entry.entry.text.split("\n")[0]
  );
}

export function inspectedImages(items: WorkItem[]): ToolImage[] {
  const images: ToolImage[] = [];
  for (const item of items) {
    if (item.kind !== "tool_group") continue;
    for (const entry of toolEntriesForGroup(item)) {
      const name = normalizeToolNameCandidate(entry.label);
      if (name === "computer") {
        images.push(...computerImages(entry));
        continue;
      }
      if (name !== "read_media" && name !== "browser_use") continue;
      const metadata = entry.entry.metadata;
      if (metadata?.success === false || entry.status === "failed") continue;
      const result = objectValue(metadata?.result);
      if (!stringValue(result?.mime_type)?.startsWith("image/")) continue;
      const path = stringValue(result?.path) ?? stringValue(objectValue(metadata?.arguments)?.path);
      if (!path) continue;
      images.push({ key: entry.key, path, uploadId: stringValue(result?.tool_image_upload_id) });
    }
  }
  return images;
}

/** What the agent saw, also when one of its actions failed. */
function computerImages(entry: ToolListEntry): ToolImage[] {
  const saved = objectValue(entry.entry.metadata?.result)?.images;
  const intent = stringValue(toolArguments(entry.entry.metadata?.arguments)?.intent) ?? entry.displayLabel;
  return (Array.isArray(saved) ? saved : []).flatMap((value, index) => {
    const image = objectValue(value);
    const uploadId = stringValue(image?.tool_image_upload_id);
    if (!uploadId) return [];
    const path = image?.kind === "zoom" ? msg("session.zoomIntent", { value0: intent }) : intent;
    return [{ key: `${entry.key}-${index}`, path, uploadId }];
  });
}

/** What the agent is doing right now, in the words of its latest tool call. */
export function currentStepText(items: readonly WorkItem[]): string | null {
  for (const item of items.toReversed()) {
    if (item.kind !== "tool_group" || item.subAgentId) continue;
    const entry = toolEntriesForGroup(item).at(-1);
    if (entry) return (toolSubtitle(entry) || entry.displayLabel).split("\n")[0];
  }
  return null;
}
