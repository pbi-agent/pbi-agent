import { todoIntent } from "./toolIcons";
import { msg } from "@/i18n";
import type { ObservabilityEventSummary } from "@/types";
import { toolPurpose } from "../dashboard/callIdentity";

export function runPath(
  id: string,
  scope?: "workspace" | "global",
  filters?: URLSearchParams,
  step?: number,
) {
  const query = new URLSearchParams(filters);
  query.delete("trace");
  if (step == null) query.delete("step");
  else query.set("step", String(step));
  if (scope === "global") query.set("scope", "global");
  return `/dashboard/runs/${encodeURIComponent(id)}${query.size ? `?${query}` : ""}`;
}

const actions = new Map(
  Object.entries({
    "browser_use:open": "openPage",
    "browser_use:goto": "openPage",
    "browser_use:click": "click",
    "browser_use:hover": "hover",
    "browser_use:type": "type",
    "browser_use:press": "press",
    "browser_use:scroll": "scroll",
    "browser_use:screenshot": "screenshot",
    "browser_use:snapshot": "snapshot",
    "browser_use:js": "js",
    "browser_use:cdp": "cdp",
    "browser_use:tabs": "tabs",
    "browser_use:close": "close",
    "browser_use:wait": "wait",
    "browser_use:upload": "upload",
    "browser_use:events": "events",
    "browser_use:record": "record",
    "web_search:docs": "docs",
    "web_search:troubleshoot": "troubleshoot",
    "shell:git_status": "git_status",
    "shell:git_log": "git_log",
    "shell:git_diff": "git_diff",
    "shell:web_tests": "web_tests",
    "shell:rg": "findFiles",
    "shell:grep": "findFiles",
    "shell:find": "findFiles",
    "shell:pytest": "runTests",
    "shell:cat": "readFile",
    "shell:ls": "listFiles",
    "sub_agent:review": "review",
    "sub_agent:investigate": "investigate",
    "sub_agent:implement": "implement",
    "sub_agent:test": "test",
    "memory:add": "addMemory",
    "memory:update": "editMemory",
    "memory:delete": "removeMemory",
  } as const),
);
function inferredAction(name: string, action: string) {
  const key = actions.get(`${name}:${action}`);
  if (key) return msg(`runAnalysis.${key}`);
  if (name === "shell" && action) return msg("runAnalysis.runCommand", { command: action });
  return [toolPurpose(name), action.replaceAll("_", " ")].filter(Boolean).join(" · ");
}
export function toolLabel(event: ObservabilityEventSummary) {
  if (event.tool_name === "todo" && event.tool_action) return todoIntent(event.tool_action, event.tool_target);
  if (event.tool_intent) return event.tool_intent;
  return [inferredAction(event.tool_name ?? "", event.tool_action ?? ""), event.tool_target]
    .filter(Boolean)
    .join(" · ");
}

export function traceLabel(event: ObservabilityEventSummary | undefined, label: string) {
  if (event && (event.tool_intent || event.tool_action || event.tool_target))
    return `${toolLabel(event)} · ${label}`;
  return label;
}
