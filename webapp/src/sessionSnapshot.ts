import { isInteractionForm } from "./events";
import type { SubAgentState } from "./store";
import type {
  ImageAttachment,
  LiveSessionSnapshot,
  MessagePartIds,
  PendingUserQuestions,
  ProcessingPhase,
  ProcessingState,
  TimelineItem,
  TimelineToolGroupEntry,
  ToolCallMetadata,
  ToolCallStatus,
  ToolGroupStatus,
  UsagePayload,
} from "./types";

function readString(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback;
}

export function readPendingUserQuestions(value: unknown): PendingUserQuestions | null {
  if (!value || typeof value !== "object") return null;
  const record = value as Record<string, unknown>;
  const promptId = readString(record.prompt_id);
  if (!promptId || !Array.isArray(record.questions)) return null;
  if (isInteractionForm(record.form) && record.form.mode !== "display") return { prompt_id: promptId, questions: [], form: record.form };
  const questions = record.questions.flatMap((rawQuestion) => {
    if (!rawQuestion || typeof rawQuestion !== "object") return [];
    const questionRecord = rawQuestion as Record<string, unknown>;
    const suggestions = Array.isArray(questionRecord.suggestions)
      ? questionRecord.suggestions.filter((suggestion): suggestion is string => typeof suggestion === "string")
      : [];
    if (suggestions.length !== 3) return [];
    const questionId = readString(questionRecord.question_id);
    const question = readString(questionRecord.question);
    if (!questionId || !question) return [];
    return [{
      question_id: questionId,
      question,
      suggestions: [suggestions[0], suggestions[1], suggestions[2]] as [string, string, string],
      recommended_suggestion_index: 0 as const,
    }];
  });
  return questions.length > 0 ? { prompt_id: promptId, questions } : null;
}

export function readOptionalString(value: unknown): string | undefined {
  return typeof value === "string" ? value : undefined;
}

function readItemCreatedAt(raw: Record<string, unknown>): string | undefined {
  return readOptionalString(raw.createdAt) ?? readOptionalString(raw.created_at);
}

function readItemUpdatedAt(raw: Record<string, unknown>): string | undefined {
  return readOptionalString(raw.updatedAt)
    ?? readOptionalString(raw.updated_at)
    ?? readItemCreatedAt(raw);
}

function itemTiming(raw: Record<string, unknown>): {
  createdAt?: string;
  updatedAt?: string;
} {
  const createdAt = readItemCreatedAt(raw);
  const updatedAt = readItemUpdatedAt(raw);
  return {
    ...(createdAt ? { createdAt } : {}),
    ...(updatedAt ? { updatedAt } : {}),
  };
}

function readStringList(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string")
    : [];
}

export function readMessagePartIds(value: unknown): MessagePartIds | undefined {
  if (!value || typeof value !== "object") return undefined;
  const record = value as Record<string, unknown>;
  const content = readString(record.content);
  if (!content) return undefined;
  return {
    content,
    file_paths: readStringList(record.file_paths),
    image_attachments: readStringList(record.image_attachments),
  };
}

function readTimelineRole(
  value: unknown,
): "user" | "assistant" | "notice" | "error" | "debug" {
  switch (value) {
    case "user":
    case "assistant":
    case "notice":
    case "error":
    case "debug":
      return value;
    default:
      return "assistant";
  }
}

function readProcessingPhase(value: unknown): ProcessingPhase | null {
  switch (value) {
    case "starting":
    case "model_wait":
    case "tool_execution":
    case "finalizing":
    case "interrupting":
    case "retry_wait":
      return value;
    default:
      return null;
  }
}

function readToolCallStatus(value: unknown): ToolCallStatus | undefined {
  switch (value) {
    case "running":
    case "completed":
    case "failed":
      return value;
    default:
      return undefined;
  }
}

function readToolGroupStatus(value: unknown): ToolGroupStatus | undefined {
  switch (value) {
    case "running":
    case "completed":
      return value;
    default:
      return undefined;
  }
}

export function isImageAttachment(value: unknown): value is ImageAttachment {
  if (value === null || typeof value !== "object") {
    return false;
  }
  return "upload_id" in value
    && typeof (value as { upload_id: unknown }).upload_id === "string";
}

function readBoolean(value: unknown): boolean | undefined {
  return typeof value === "boolean" ? value : undefined;
}

function readLineNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isInteger(value) && value > 0
    ? value
    : null;
}

function readDiffLineNumbers(
  value: unknown,
): Array<{ old: number | null; new: number | null }> | undefined {
  if (!Array.isArray(value)) {
    return undefined;
  }
  return value.map((item) => {
    if (item === null || typeof item !== "object") {
      return { old: null, new: null };
    }
    const record = item as Record<string, unknown>;
    return {
      old: readLineNumber(record.old),
      new: readLineNumber(record.new),
    };
  });
}

function readToolCallMetadata(value: unknown): ToolCallMetadata | undefined {
  if (value === null || typeof value !== "object") {
    return undefined;
  }
  const record = value as Record<string, unknown>;
  return {
    ...record,
    tool_name: readOptionalString(record.tool_name),
    path: readOptionalString(record.path),
    operation: readOptionalString(record.operation),
    success: readBoolean(record.success),
    detail: readOptionalString(record.detail),
    diff: readOptionalString(record.diff),
    diff_line_numbers: readDiffLineNumbers(record.diff_line_numbers),
    call_id: readOptionalString(record.call_id),
    status: readToolCallStatus(record.status),
    command: readOptionalString(record.command),
    working_directory: readOptionalString(record.working_directory),
    yield_time_ms:
      typeof record.yield_time_ms === "number" || typeof record.yield_time_ms === "string"
        ? record.yield_time_ms
        : undefined,
    exit_code:
      typeof record.exit_code === "number" || record.exit_code === null
        ? record.exit_code
        : undefined,
    timed_out: readBoolean(record.timed_out),
  };
}

export function readProcessingState(value: unknown): ProcessingState | null {
  if (value === null || typeof value !== "object") {
    return null;
  }
  const record = value as Record<string, unknown>;
  const active = Boolean(record.active);
  if (!active) return null;
  return {
    active,
    phase: readProcessingPhase(record.phase),
    message: typeof record.message === "string" ? record.message : null,
    active_tool_count:
      typeof record.active_tool_count === "number" ? record.active_tool_count : undefined,
  };
}

function readUsagePayload(value: unknown): UsagePayload | null {
  return value !== null && typeof value === "object"
    ? value as UsagePayload
    : null;
}

function readTurnUsage(
  value: unknown,
): { usage: UsagePayload | null; elapsedSeconds?: number } | null {
  if (value === null || typeof value !== "object") {
    return null;
  }
  const record = value as Record<string, unknown>;
  return {
    usage: readUsagePayload(record.usage),
    elapsedSeconds:
      typeof record.elapsed_seconds === "number" ? record.elapsed_seconds : undefined,
  };
}

export function readToolGroupItems(value: unknown): TimelineToolGroupEntry[] {
  if (!Array.isArray(value)) {
    return [];
  }
  return value.map((item) => {
    if (item === null || typeof item !== "object") {
      return { text: String(item ?? "") };
    }
    const record = item as Record<string, unknown>;
    return {
      text: readString(record.text),
      classes: readOptionalString(record.classes),
      metadata: readToolCallMetadata(record.metadata),
    };
  });
}

export function mapSnapshotItem(raw: Record<string, unknown>): TimelineItem | null {
  const kind = raw.kind;
  const itemId = typeof raw.itemId === "string"
    ? raw.itemId
    : typeof raw.item_id === "string"
      ? raw.item_id
      : null;
  if (!itemId || typeof kind !== "string") return null;
  if (kind === "message") {
    return {
      kind: "message",
      itemId,
      ...itemTiming(raw),
      messageId: readOptionalString(raw.message_id),
      turnRunId: readOptionalString(raw.turn_run_id),
      partIds: readMessagePartIds(raw.part_ids),
      role: readTimelineRole(raw.role),
      content: readString(raw.content),
      filePaths: Array.isArray(raw.file_paths)
        ? raw.file_paths.filter((value): value is string => typeof value === "string")
        : undefined,
      fileAttachments: Array.isArray(raw.file_attachments) ? raw.file_attachments.filter(isImageAttachment) : undefined,
      imageAttachments: Array.isArray(raw.image_attachments)
        ? raw.image_attachments.filter(isImageAttachment)
        : undefined,
      markdown: Boolean(raw.markdown),
      subAgentId: readOptionalString(raw.sub_agent_id) ?? readOptionalString(raw.subAgentId),
      turnUsage: readTurnUsage(raw.turn_usage ?? raw.turnUsage),
    };
  }
  if (kind === "thinking") {
    return {
      kind: "thinking",
      itemId,
      ...itemTiming(raw),
      title: readString(raw.title, "Thinking"),
      content: readString(raw.content),
      subAgentId: readOptionalString(raw.sub_agent_id) ?? readOptionalString(raw.subAgentId),
    };
  }
  if (kind === "tool_group") {
    return {
      kind: "tool_group",
      itemId,
      ...itemTiming(raw),
      label: readString(raw.label, "Tool calls"),
      status: readToolGroupStatus(raw.status),
      items: readToolGroupItems(raw.items),
      subAgentId: readOptionalString(raw.sub_agent_id) ?? readOptionalString(raw.subAgentId),
    };
  }
  return null;
}

export function normalizeSnapshotSubAgents(
  subAgents: LiveSessionSnapshot["sub_agents"],
): Record<string, SubAgentState> {
  return Object.fromEntries(
    Object.entries(subAgents).map(([subAgentId, subAgent]) => {
      const record = subAgent as Record<string, unknown>;
      const waitMessage = typeof record.waitMessage === "string"
        ? record.waitMessage
        : typeof record.wait_message === "string"
          ? record.wait_message
          : null;
      const sessionUsage = readUsagePayload(record.session_usage);
      const turnUsage = readTurnUsage(record.turn_usage);
      return [
        subAgentId,
        {
          title: readString(record.title, subAgentId),
          status: readString(record.status, "completed"),
          ...(typeof record.intent === "string" && record.intent ? { intent: record.intent } : {}),
          ...(waitMessage ? { waitMessage } : {}),
          ...(record.processing ? { processing: readProcessingState(record.processing) } : {}),
          ...(sessionUsage ? { sessionUsage } : {}),
          ...(turnUsage ? { turnUsage } : {}),
        },
      ];
    }),
  );
}
