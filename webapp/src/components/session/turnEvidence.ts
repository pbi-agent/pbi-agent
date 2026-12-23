import type { TimelineItem, ToolCallMetadata } from "../../types";
import { toolFailed } from "./toolStatus";

export type Source = { url: string; title: string; snippet: string; domain: string };
export type TurnEvidence = { sources: Map<string, Source>; files: Set<string> };

export function sourceKey(href: unknown) {
  if (typeof href !== "string") return null;
  try {
    const url = new URL(href);
    if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) return null;
    url.hash = "";
    return url.href;
  } catch {
    return null;
  }
}

function record(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

function text(value: unknown) {
  return typeof value === "string" ? value.trim() : "";
}

function collectSources(rows: unknown, sources: TurnEvidence["sources"]) {
  if (!Array.isArray(rows)) return;
  for (const row of rows) {
    const source = record(row);
    const url = text(source.url);
    const key = sourceKey(url);
    if (!key) continue;
    const prev = sources.get(key);
    const domain = new URL(key).hostname;
    sources.set(key, {
      domain, url: prev?.url ?? url,
      title: text(source.title) || prev?.title || domain,
      snippet: prev?.snippet || text(source.snippet),
    });
  }
}

function collect(metadata: ToolCallMetadata, { sources, files }: TurnEvidence) {
  if (metadata.status === "running" || toolFailed(metadata) || metadata.error) return;
  const result = record(metadata.result);
  if (result.error) return;
  const args = record(metadata.arguments);
  const tool = metadata.tool_name;
  if (tool === "web_search" || tool === "read_web_url") {
    const rows = tool === "web_search" ? result.sources ?? args.sources : [{
      url: result.url ?? args.url, title: result.title,
      snippet: text(result.markdown).slice(0, 320),
    }];
    collectSources(rows, sources);
  } else if (tool === "apply_patch" && (metadata.success === true || metadata.status === "completed")) {
    const paths = metadata.affected_paths ?? [metadata.path];
    if (Array.isArray(paths)) {
      for (const path of paths) if (typeof path === "string" && path) files.add(path);
    }
  }
}

// Keep one disclosure on the last answer after the work, never on a later turn.
export function evidenceByAnswer(items: TimelineItem[]) {
  const answers = new Map<string, TurnEvidence>();
  let evidence: TurnEvidence = { sources: new Map(), files: new Set() };
  let answer: string | undefined;
  for (const item of items) {
    if (item.subAgentId) continue;
    if (item.kind === "message" && item.role === "user") {
      if (item.content.startsWith("<background_task_result ")) continue;
      evidence = { sources: new Map(), files: new Set() };
      answer = undefined;
    } else if (item.kind === "tool_group") {
      for (const { metadata } of item.items) {
        if (metadata) collect(metadata, evidence);
      }
    } else if (item.kind === "message" && item.role === "assistant") {
      if (answer) answers.delete(answer);
      answer = item.itemId;
      answers.set(answer, evidence);
    }
  }
  for (const [id, value] of answers) {
    if (!value.sources.size && !value.files.size) answers.delete(id);
  }
  return answers;
}
