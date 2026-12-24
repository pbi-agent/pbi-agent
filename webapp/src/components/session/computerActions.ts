import { toolArguments, objectValue } from "./toolValues";

const CLICKS: Record<string, string> = {
  click: "Click",
  double_click: "Double-click",
  triple_click: "Triple-click",
  right_click: "Right-click",
};

function word(value: unknown, fallback = "") {
  return typeof value === "string" || typeof value === "number" ? String(value) : fallback;
}

function place(action: Record<string, unknown>, x = "x", y = "y") {
  if (action.ref) return word(action.ref);
  if (action.name) return `“${word(action.name)}”`;
  return action[x] === undefined ? "" : `${Math.round(Number(action[x]))}, ${Math.round(Number(action[y]))}`;
}

const quoted = (action: Record<string, unknown>) => `“${word(action.text)}”`;

const DESCRIPTIONS: Record<string, (action: Record<string, unknown>) => string> = {
  screenshot: () => "Look at the screen",
  zoom: (action) => `Zoom in at ${place(action)}`,
  find: (action) => (action.text ? `Find ${quoted(action)}` : "List the controls"),
  move: (action) => `Point at ${place(action)}`,
  drag: (action) => `Drag ${place(action)} to ${place(action, "to_x", "to_y")}`,
  scroll: (action) => `Scroll ${word(action.direction, "down")}`,
  type: (action) => `Type ${quoted(action)}`,
  set: (action) => `Set ${place(action)} to ${quoted(action)}`,
  key: (action) =>
    `Press ${word(action.keys)}${Number(action.repeat) > 1 ? ` ${word(action.repeat)} times` : ""}`,
  wait: (action) =>
    action.text
      ? `Wait for ${quoted(action)}${action.gone ? " to go away" : ""}`
      : `Wait ${word(action.seconds, "1")} s`,
  open_app: (action) => `Open ${quoted(action)}`,
  list_apps: () => "List running apps",
};

/** One short line per desktop action, in the words a person would use. */
function describe(action: Record<string, unknown>): string {
  const type = word(action.type);
  if (type in CLICKS) {
    const held = action.modifiers ? `${word(action.modifiers)}+` : "";
    return `${held}${CLICKS[type]} ${place(action)}`;
  }
  return DESCRIPTIONS[type]?.(action) ?? type;
}

export function computerCall(rawArguments: unknown) {
  const args = toolArguments(rawArguments);
  const actions = Array.isArray(args?.actions) ? args.actions : [];
  return {
    intent: word(args?.intent) || "Desktop",
    target: word(args?.app) || "Full screen",
    steps: actions.map((action) => describe(objectValue(action) ?? {})),
  };
}
