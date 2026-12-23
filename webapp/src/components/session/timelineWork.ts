import type { TimelineThinkingItem, TimelineToolGroupEntry, TimelineToolGroupItem } from "../../types";
import { executionStatus } from "./ExecutionTrace";
import { type ToolImage } from "./ToolImageGallery";
import { type CountSummaryItem } from "./WorkingSummary";
import { parseBackgroundResult, type BackgroundResultInfo, type WorkItem } from "./timelineUnits";
import { isKnownTool } from "./toolIcons";
import { toolItemStatus } from "./toolStatus";

export function objectValue(value: unknown): Record<string, unknown> | undefined {
  return value && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown>
    : undefined;
}

// Saved tool calls may keep their arguments as serialized JSON.
export function toolArguments(value: unknown): Record<string, unknown> | undefined {
  if (typeof value !== "string") return objectValue(value);
  try {
    return objectValue(JSON.parse(value));
  } catch {
    return undefined;
  }
}

function stringValue(value: unknown): string | undefined {
  return typeof value === "string" && value.length > 0 ? value : undefined;
}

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

function friendlyToolName(toolName: string) {
  const labels: Record<string, string> = {
    computer: "Desktop",
    interact: "Interact",
    ask_form: "Ask form",
    ask_user: "Ask user",
    read_media: "Read media",
    read_web_url: "Read webpage",
    shell: "Command",
    sub_agent: "Ask agent",
    web_search: "Search web",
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

type ToolCategory = "read" | "search" | "shell" | "desktop" | "sub-agent" | "question" | "other";

function categorizeTool(toolName: string): ToolCategory {
  if (["read_media", "read_web_url"].includes(toolName)) return "read";
  if (toolName === "web_search") return "search";
  if (toolName === "shell") return "shell";
  if (toolName === "computer") return "desktop";
  if (toolName === "sub_agent") return "sub-agent";
  if (toolName === "ask_user" || toolName === "ask_form") return "question";
  return "other";
}

function categoryCountItems(counts: Map<ToolCategory, number>): CountSummaryItem[] {
  const labels: Record<ToolCategory, { singular: string; plural: string }> = {
    read: { singular: "read", plural: "reads" },
    search: { singular: "search", plural: "searches" },
    shell: { singular: "shell", plural: "shells" },
    desktop: { singular: "desktop step", plural: "desktop steps" },
    "sub-agent": { singular: "agent", plural: "agents" },
    question: { singular: "question", plural: "questions" },
    other: { singular: "other", plural: "others" },
  };
  return (["read", "search", "shell", "desktop", "sub-agent", "question", "other"] as ToolCategory[]).map((category) => ({
    key: category,
    count: counts.get(category) ?? 0,
    singular: labels[category].singular,
    plural: labels[category].plural,
  }));
}

function toolEntriesForGroup(item: TimelineToolGroupItem): ToolListEntry[] {
  return item.items.map((entry, index) => {
    const label = toolNameFor(entry, item.label);
    const status = toolItemStatus(entry) ?? item.status ?? null;
    const category = categorizeTool(label);
    return {
      key: `${item.itemId}-${index}`,
      itemId: item.itemId,
      label,
      displayLabel: friendlyToolName(label),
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

export function workRunCountItems(items: WorkItem[], showSubAgentCards: boolean): CountSummaryItem[] {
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
    for (const entry of toolEntriesForGroup(item)) {
      if (entry.status === "failed") failureCount += 1;
      categoryCounts.set(entry.category, (categoryCounts.get(entry.category) ?? 0) + 1);
    }
  }

  if (showSubAgentCards) {
    categoryCounts.set("sub-agent", (categoryCounts.get("sub-agent") ?? 0) + subAgentIds.size);
  }

  return [
    { key: "failed", count: failureCount, singular: "failed", plural: "failed" },
    { key: "thought", count: thinkingCount, singular: "thought", plural: "thoughts" },
    ...categoryCountItems(categoryCounts),
    {
      key: "background",
      count: backgroundCount,
      singular: "background result",
      plural: "background results",
    },
  ];
}

type ToolListEntry = {
  key: string;
  itemId: string;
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

export function buildWorkingGroups(items: WorkItem[], showSubAgentCards: boolean): WorkingGroup[] {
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
    groups.push(...toolEntriesForGroup(item).map((entry) => ({
      kind: "tool" as const,
      key: `tool-${entry.key}`,
      entry,
    })));
  }
  flushSubAgent();
  flushThinking();
  return groups;
}

function interactStatus(entry: ToolListEntry): string | undefined {
  const metadata = entry.entry.metadata;
  if (normalizeToolNameCandidate(entry.label) !== "interact") return undefined;
  const args = toolArguments(metadata?.arguments);
  if (args?.help) return "Reading component help";
  const report = args?.mode === "display";
  if (entry.status === "running") return report ? "Preparing report" : "Waiting for your answer";
  if (entry.status === "failed") return report ? "Report failed" : "Question failed";
  if (report) return "Report shown";
  return objectValue(metadata?.result)?.status === "cancelled" ? "Question cancelled" : "Question answered";
}

export function toolSubtitle(entry: ToolListEntry) {
  const interaction = interactStatus(entry);
  if (interaction) return interaction;
  const args = objectValue(entry.entry.metadata?.arguments);
  const task = entry.label === "sub_agent" && stringValue(args?.task)?.trim();
  if (task) return task;
  const intent = stringValue(entry.entry.metadata?.intent) ?? stringValue(args?.intent);
  if (intent?.trim()) return intent.trim();

  return toolTarget(entry, args);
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

function baseName(value: string) {
  const trimmed = value.trim().replace(/[\\/]+$/, "");
  const parts = trimmed.split(/[\\/]/);
  return parts[parts.length - 1] || trimmed;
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
      if (name !== "read_media") continue;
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
    const path = image?.kind === "zoom" ? `${intent} (zoom)` : intent;
    return [{ key: `${entry.key}-${index}`, path, uploadId }];
  });
}

export type LastWorkIntent = { text: string; toolName: string };

function entryWorkIntent(entry: ToolListEntry): LastWorkIntent | null {
  const toolName = normalizeToolNameCandidate(entry.label) ?? entry.label;
  const args = objectValue(entry.entry.metadata?.arguments);
  const intent = (stringValue(entry.entry.metadata?.intent) ?? stringValue(args?.intent))?.trim();
  if (toolName === "shell") {
    const text = intent || stringValue(entry.entry.metadata?.command) || stringValue(args?.command);
    return text?.trim() ? { text: text.trim().split("\n")[0], toolName } : null;
  }
  const direct = interactStatus(entry) ?? intent;
  if (direct) return { text: direct, toolName };
  const subtitle = toolSubtitle(entry)?.split("\n")[0]?.trim();
  const target = subtitle ? (/[\\/]/.test(subtitle) && !/\s/.test(subtitle) ? baseName(subtitle) : subtitle) : "";
  return { text: target ? `${entry.displayLabel} ${target}` : entry.displayLabel, toolName };
}

export function lastWorkIntent(items: WorkItem[]): LastWorkIntent | null {
  for (let i = items.length - 1; i >= 0; i -= 1) {
    const item = items[i];
    if (item.kind !== "tool_group" || item.subAgentId) continue;
    const entries = toolEntriesForGroup(item);
    for (let j = entries.length - 1; j >= 0; j -= 1) {
      const intent = entryWorkIntent(entries[j]);
      if (intent) return intent;
    }
  }
  return null;
}
