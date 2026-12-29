import { createElement } from "react";
import { msg } from "@/i18n";
import {
  CircleCheckIcon, CircleDotIcon, CircleIcon, CircleSlashIcon, ListChecksIcon,
  CircleAlertIcon, ClipboardListIcon, ListXIcon, OctagonAlertIcon, WrenchIcon,
  BotIcon,
  BrainIcon,
  GlobeIcon,
  ImageIcon,
  MessageCircleQuestionMarkIcon,
  MonitorIcon,
  MousePointerClickIcon,
  SearchIcon,
  TerminalIcon,
} from "lucide-react";

export const toolIcons = {
  computer: MonitorIcon,
  interact: MessageCircleQuestionMarkIcon,
  ask_form: MessageCircleQuestionMarkIcon,
  ask_user: MessageCircleQuestionMarkIcon,
  browser_use: MousePointerClickIcon,
  memory: BrainIcon,
  todo: ListChecksIcon,
  read_media: ImageIcon,
  read_web_url: GlobeIcon,
  shell: TerminalIcon,
  sub_agent: BotIcon,
  web_search: SearchIcon,
};

export function isKnownTool(name: string): name is keyof typeof toolIcons {
  return Object.hasOwn(toolIcons, name);
}

const todoActions = {
  read: ClipboardListIcon,
  replace: ListChecksIcon,
  clear: ListXIcon,
  start: CircleDotIcon,
  complete: CircleCheckIcon,
  pending: CircleIcon,
  block: OctagonAlertIcon,
  drop: CircleSlashIcon,
  invalid: CircleAlertIcon,
};

function isTodoAction(action: unknown): action is keyof typeof todoActions {
  return typeof action === "string" && Object.hasOwn(todoActions, action);
}

export function toolIcon(name: string, action?: unknown) {
  if (name === "todo" && isTodoAction(action)) return todoActions[action];
  return isKnownTool(name) ? toolIcons[name] : WrenchIcon;
}

export function ToolIcon({ name, action, className }: { name: string; action?: unknown; className?: string }) {
  return createElement(toolIcon(name, action), { className, "aria-hidden": true });
}

export function todoIntent(action: unknown, target: unknown) {
  if (!isTodoAction(action)) return msg("observability.toolPurpose.todo");
  return msg(`runAnalysis.todo.${action}`, { count: Number(target) });
}

const stepActions = new Map([
  ["progress", "start"], ["done", "complete"], ["pending", "pending"],
  ["blocked", "block"], ["dropped", "drop"],
]);

export function todoPresentation(args: Record<string, unknown> | undefined) {
  const count = Array.isArray(args?.items) ? args.items.length : undefined;
  let action = args?.action;
  if (action === "replace" && count === 0) action = "clear";
  if (action === "update") action = stepActions.get(String(args?.status)) ?? "invalid";
  return { action, label: todoIntent(action, count ?? args?.id) };
}
