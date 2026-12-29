import type { InteractionForm } from "./api-types.generated";
import type { WebEvent } from "./types";

const EVENT_TYPES = new Set([
  "server.connected",
  "server.heartbeat",
  "server.replay_incomplete",
  "session_reset",
  "session_identity",
  "input_state",
  "wait_state",
  "processing_state",
  "user_questions_requested",
  "user_questions_resolved",
  "next_prompt_suggested",
  "queued_follow_ups_updated",
  "todo_updated",
  "background_tasks_updated",
  "usage_updated",
  "message_added",
  "message_rekeyed",
  "message_removed",
  "thinking_updated",
  "tool_group_added",
  "sub_agent_state",
  "session_state",
  "session_runtime_updated",
  "welcome",
  "session_created",
  "session_updated",
  "board_stages_updated",
  "task_updated",
  "task_deleted",
  "schedules_updated",
  "turn_activity",
  "memory_changed",
  "live_session_started",
  "live_session_updated",
  "live_session_bound",
  "live_session_ended",
  "workspace_switched",
]);

const MESSAGE_ROLES = new Set(["user", "assistant", "notice", "error", "debug"]);
const QUEUED_FOLLOW_UP_DELIVERIES = new Set(["checkpoint", "after_finish"]);

export function parseSseEvent(data: string): WebEvent | null {
  let value: unknown;
  try {
    value = JSON.parse(data);
  } catch {
    return null;
  }
  if (!isRecord(value)) {
    return null;
  }
  const payload = value.payload;
  if (
    typeof value.seq !== "number"
    || !Number.isInteger(value.seq)
    || value.seq < 0
    || typeof value.type !== "string"
    || typeof value.created_at !== "string"
    || !isRecord(payload)
    || !EVENT_TYPES.has(value.type)
    || !isValidPayload(value.type, payload)
  ) {
    return null;
  }
  return value as WebEvent;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isString(value: unknown): value is string {
  return typeof value === "string";
}

function isReplayReason(value: unknown): boolean {
  return value === "cursor_too_old"
    || value === "cursor_ahead"
    || value === "subscriber_queue_overflow";
}

const chartKinds = ["bar", "line", "donut"];
const displayKinds = [...chartKinds, "note", "metric", "kpi", "progress", "table", "cards", "changes", "preview", "steps"];
const inputKinds = ["single", "multi", "text", "textarea", "number", "toggle"];

function reportText(value: unknown): value is string {
  return isString(value) && !!value.trim() && Array.from(value).length <= 200;
}

function validReport(field: Record<string, unknown>): boolean {
  if (field.presentation != null && (field.kind !== "table" || !["table", "cards", "auto"].some((v) => v === field.presentation))) return false;
  if (field.kind !== "changes" && field.items != null) return false;
  if (field.kind !== "changes" && field.kind !== "preview") return field.before_label == null && field.after_label == null;
  if (field.default != null || ![field.before_label, field.after_label].every((label) => label == null || reportText(label))) return false;
  if (field.kind === "preview") {
    return Array.isArray(field.rows) && field.rows.length >= 2 && field.rows.length <= 12
      && field.rows.every((row) => Array.isArray(row) && row.length === 3
        && row.every((cell) => reportText(cell) && cell.split("\n").length <= 8));
  }
  return field.rows == null && Array.isArray(field.items) && field.items.length > 0 && field.items.length <= 30
    && field.items.every((item) => isRecord(item) && reportText(item.title)
      && (item.status == null || (isString(item.status) && ["improvement", "regression", "attention", "unchanged", "neutral", "added", "removed"].includes(item.status)))
      && (item.impact == null || reportText(item.impact))
      && (item.before == null ? item.status === "added" : reportText(item.before))
      && (item.after == null ? item.status === "removed" : reportText(item.after)));
}

function validChartRows(kind: string, rows: unknown, options: unknown): boolean {
  if (options != null && (kind === "donut" || !Array.isArray(options) || options.length !== 2
    || !options.every(name => isString(name) && name.trim() && name.length <= 200) || options[0] === options[1])) return false;
  if (!Array.isArray(rows) || rows.length < 2 || rows.length > (kind === "donut" ? 6 : 30)) return false;
  const labels = new Set<string>();
  let positive = false;
  for (const row of rows) {
    if (!Array.isArray(row) || row.length !== (options ? 3 : 2) || !row.every(isString) || labels.has(row[0])) return false;
    labels.add(row[0]);
    for (const raw of row.slice(1)) {
      const value = Number(raw);
      if (!/^-?[0-9]+(?:\.[0-9]+)?$/.test(raw) || Math.abs(value) > Number.MAX_SAFE_INTEGER) return false;
      if (kind === "donut" && value < 0) return false;
      if (value > 0) positive = true;
    }
  }
  return kind !== "donut" || positive;
}

function editableField(field: unknown): boolean {
  return isRecord(field) && isString(field.kind)
    && (inputKinds.includes(field.kind) || (field.selectable === true && (field.kind === "table" || field.kind === "cards")));
}

function validLayout(value: Record<string, unknown>, fields: unknown[]): boolean {
  if (value.columns != null && ![1, 2, 3].some((n) => n === value.columns)) return false;
  if (value.layout != null && !["sections", "tabs", "accordion"].some((kind) => kind === value.layout)) return false;
  const groups = new Set(fields.map((f) => isRecord(f) ? f.group ?? null : null));
  if (groups.has(null)) return groups.size === 1 && value.layout == null;
  return groups.size <= 6 && (value.layout !== "tabs" || groups.size >= 2)
    && Array.from(groups).every((name) => isString(name) && name.length > 0 && name.trim() === name);
}

function validFieldRows(kind: string, rows: unknown): boolean {
  if (kind === "cards") {
    return Array.isArray(rows) && rows.length >= 2 && rows.length <= 6
      && rows.every((row) => Array.isArray(row) && row.length === 3 && row.every(isString));
  }
  if (kind === "table") {
    return Array.isArray(rows) && rows.length <= 100
      && rows.every((row) => Array.isArray(row) && row.length > 0 && row.every(isString));
  }
  return true;
}

function validFieldDefault(value: unknown): boolean {
  return value == null || isString(value) || typeof value === "number"
    || typeof value === "boolean" || (Array.isArray(value) && value.every(isString));
}

function validFieldKind(
  field: Record<string, unknown>,
  display: boolean,
): field is Record<string, unknown> & { kind: string } {
  return isString(field.kind) && (displayKinds.includes(field.kind) || (!display && inputKinds.includes(field.kind)))
    && (field.selectable === undefined || field.selectable === false
      || (field.selectable === true && (field.kind === "table" || field.kind === "cards") && !display));
}

function validTrend(field: Record<string, unknown>): boolean {
  if (field.trend == null && field.good_trend == null) return true;
  return field.kind === "kpi" && (field.trend == null || Number.isFinite(field.trend))
    && (field.good_trend == null || field.good_trend === "up" || field.good_trend === "down");
}

function validSteps(field: Record<string, unknown>): boolean {
  if (field.kind !== "steps") return field.steps == null;
  return field.default == null && field.rows == null
    && Array.isArray(field.steps) && field.steps.length > 0 && field.steps.length <= 30
    && field.steps.every((step) => isRecord(step) && reportText(step.title)
      && (step.detail == null || reportText(step.detail))
      && (step.status == null || ["done", "active", "pending", "failed"].some((status) => status === step.status)));
}

function validDescriptions(field: Record<string, unknown>): boolean {
  if (field.descriptions == null) return true;
  return (field.kind === "single" || field.kind === "multi")
    && Array.isArray(field.descriptions) && field.descriptions.every(reportText)
    && Array.isArray(field.options) && field.options.length === field.descriptions.length;
}

function validInteractionField(field: unknown, display: boolean): boolean {
  return isRecord(field) && isString(field.id) && isString(field.label)
    && validFieldKind(field, display) && validReport(field)
    && validTrend(field) && validSteps(field) && validDescriptions(field)
    && (field.kind !== "kpi" || Number.isFinite(field.default) || (isString(field.default) && field.default.trim() !== ""))
    && (!chartKinds.includes(field.kind) || validChartRows(field.kind, field.rows, field.options))
    && validFieldRows(field.kind, field.rows)
    && (field.options == null || (Array.isArray(field.options) && field.options.every(isString)))
    && validFieldDefault(field.default);
}

export function isInteractionForm(value: unknown): value is InteractionForm {
  return isRecord(value) && isString(value.title)
    && (value.description == null || isString(value.description))
    && Array.isArray(value.fields) && value.fields.length > 0 && value.fields.length <= 12
    && validLayout(value, value.fields)
    && (value.mode === undefined || value.mode === "input" || value.mode === "display")
    && (value.mode === "display" || value.fields.some(editableField))
    && value.fields.every((field) => validInteractionField(field, value.mode === "display"));
}

function isValidUserQuestionsRequestedPayload(payload: Record<string, unknown>): boolean {
  if (!isString(payload.prompt_id) || !Array.isArray(payload.questions)) {
    return false;
  }
  if (payload.form != null) return payload.questions.length === 0 && isInteractionForm(payload.form) && payload.form.mode !== "display";
  return payload.questions.length > 0 && payload.questions.every((question) => {
    if (!isRecord(question)) return false;
    if (!isString(question.question_id) || !isString(question.question)) return false;
    if (
      !Array.isArray(question.suggestions)
      || question.suggestions.length !== 3
      || !question.suggestions.every(isString)
    ) {
      return false;
    }
    if (!("recommended_suggestion_index" in question)) return true;
    const index = question.recommended_suggestion_index;
    return typeof index === "number" && Number.isInteger(index) && index >= 0 && index <= 2;
  });
}

function isValidMessageItemPayload(payload: Record<string, unknown>): boolean {
  return isString(payload.item_id)
    && MESSAGE_ROLES.has(String(payload.role))
    && isString(payload.content)
    && isValidOptionalStringArray(payload, "file_paths")
    && isValidOptionalImageAttachments(payload.file_attachments)
    && isValidOptionalImageAttachments(payload.image_attachments)
    && isValidOptionalMessagePartIds(payload.part_ids);
}

function isValidQueuedFollowUpsPayload(payload: Record<string, unknown>): boolean {
  const items = payload.queued_follow_ups;
  if (!Array.isArray(items)) return false;
  return items.every((item) => {
    if (!isRecord(item)) return false;
    return isString(item.id)
      && QUEUED_FOLLOW_UP_DELIVERIES.has(String(item.delivery))
      && isString(item.text)
      && isValidOptionalStringArray(item, "file_paths")
      && isValidOptionalImageAttachments(item.image_attachments)
      && typeof item.image_count === "number"
      && Number.isInteger(item.image_count)
      && item.image_count >= 0
      && isString(item.created_at)
      && typeof item.failed === "boolean"
      && (!("error" in item) || item.error === null || isString(item.error));
  });
}

function isValidOptionalStringArray(payload: Record<string, unknown>, key: string): boolean {
  return !(key in payload) || (Array.isArray(payload[key]) && payload[key].every(isString));
}

function isValidOptionalImageAttachments(value: unknown): boolean {
  if (value === undefined) return true;
  if (!Array.isArray(value)) return false;
  return value.every((attachment) => {
    if (!isRecord(attachment)) return false;
    return isString(attachment.upload_id)
      && isString(attachment.name)
      && isString(attachment.preview_url);
  });
}

function isValidOptionalMessagePartIds(value: unknown): boolean {
  if (value === undefined || value === null) return true;
  if (!isRecord(value) || !isString(value.content)) return false;
  return isValidOptionalStringArray(value, "file_paths")
    && isValidOptionalStringArray(value, "image_attachments");
}

type PayloadValidator = (payload: Record<string, unknown>) => boolean;

const payloadValidators: Partial<Record<string, PayloadValidator>> = {
  "server.replay_incomplete": (payload) => isReplayReason(payload.reason)
    && Number.isInteger(payload.requested_since)
    && Number.isInteger(payload.resolved_since)
    && Number.isInteger(payload.latest_seq)
    && (!("oldest_available_seq" in payload)
      || payload.oldest_available_seq === null
      || Number.isInteger(payload.oldest_available_seq))
    && typeof payload.snapshot_required === "boolean",
  input_state: (payload) => typeof payload.enabled === "boolean",
  wait_state: (payload) => typeof payload.active === "boolean",
  processing_state: (payload) => typeof payload.active === "boolean",
  user_questions_requested: isValidUserQuestionsRequestedPayload,
  user_questions_resolved: (payload) => isString(payload.prompt_id),
  next_prompt_suggested: (payload) => isString(payload.text),
  queued_follow_ups_updated: isValidQueuedFollowUpsPayload,
  todo_updated: ({ todo }) => isRecord(todo) && Number.isInteger(todo.revision)
    && typeof todo.current === "boolean" && typeof todo.enabled === "boolean"
    && Array.isArray(todo.items) && todo.items.every(item => isRecord(item) && isString(item.text)
      && isString(item.status) && ["done", "pending", "progress", "blocked", "dropped"].includes(item.status)),
  background_tasks_updated: (payload) => Array.isArray(payload.background_tasks)
    && payload.background_tasks.every(
      (task) => isRecord(task) && isString(task.task_id) && isString(task.status),
    ),
  usage_updated: (payload) => (payload.scope === "session" || payload.scope === "turn")
    && isRecord(payload.usage),
  message_added: isValidMessageItemPayload,
  message_rekeyed: (payload) => isString(payload.old_item_id)
    && isRecord(payload.item)
    && isValidMessageItemPayload(payload.item),
  message_removed: (payload) => isString(payload.item_id),
  thinking_updated: (payload) => isString(payload.item_id)
    && isString(payload.title)
    && isString(payload.content),
  tool_group_added: (payload) => isString(payload.item_id) && isString(payload.label),
  sub_agent_state: (payload) => isString(payload.sub_agent_id)
    && isString(payload.title)
    && isString(payload.status),
  turn_activity: (payload) => isString(payload.live_session_id)
    && (payload.session_id === null || isString(payload.session_id))
    && (payload.terminated === undefined || typeof payload.terminated === "boolean")
    && (payload.activity === "running" || payload.activity === "completed"
      || (payload.activity === "input" && isString(payload.prompt_id))),
  memory_changed: (payload) => isString(payload.content)
    && (payload.action === "add" || payload.action === "update" || payload.action === "delete"),
  session_state: (payload) => payload.state === "starting"
    || payload.state === "running"
    || payload.state === "ended",
  session_runtime_updated: (payload) => isString(payload.provider)
    && isString(payload.model)
    && isString(payload.reasoning_effort)
    && typeof payload.compact_threshold === "number",
  welcome: (payload) => typeof payload.interactive === "boolean"
    && (!("model" in payload) || payload.model === null || isString(payload.model))
    && (!("reasoning_effort" in payload)
      || payload.reasoning_effort === null
      || isString(payload.reasoning_effort))
    && (!("single_turn_hint" in payload)
      || payload.single_turn_hint === null
      || isString(payload.single_turn_hint)),
};

function isValidPayload(type: string, payload: Record<string, unknown>): boolean {
  return payloadValidators[type]?.(payload) ?? true;
}
