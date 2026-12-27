import { msg } from "@/i18n";
import { toolArguments, objectValue } from "./toolValues";

const CLICKS: Record<string, string> = {
  get click() { return msg("session.click"); },
  get double_click() { return msg("session.doubleClick"); },
  get triple_click() { return msg("session.tripleClick"); },
  get right_click() { return msg("session.rightClick"); },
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

function direction(value: unknown) {
  const key = word(value, "down");
  return key === "up" || key === "down" || key === "left" || key === "right"
    ? msg(`session.scrollDirections.${key}`) : key;
}

const DESCRIPTIONS: Record<string, (action: Record<string, unknown>) => string> = {
  screenshot: () => msg("session.lookAtTheScreen"),
  zoom: (action) => msg("session.zoomInAt", { value0: place(action) }),
  find: (action) => (action.text ? msg("session.find", { value0: quoted(action) }) : msg("session.listTheControls")),
  move: (action) => msg("session.pointAt", { value0: place(action) }),
  drag: (action) => msg("session.dragTo", { value0: place(action), value1: place(action, "to_x", "to_y") }),
  scroll: (action) => msg("session.scroll", { value0: direction(action.direction) }),
  type: (action) => msg("session.type", { value0: quoted(action) }),
  set: (action) => msg("session.setTo", { value0: place(action), value1: quoted(action) }),
  key: (action) =>
    msg("session.press", { value0: word(action.keys), value1: Number(action.repeat) > 1 ? ` ${msg("session.times", { value0: word(action.repeat) })}` : "" }),
  wait: (action) =>
    action.text
      ? msg(action.gone ? "session.waitForGone" : "session.waitFor", { target: quoted(action) })
      : msg("session.waitS", { value0: word(action.seconds, "1") }),
  open_app: (action) => msg("session.openApplication", { value0: quoted(action) }),
  list_apps: () => msg("session.listRunningApps"),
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
    intent: word(args?.intent) || msg("session.desktop"),
    target: word(args?.app) || msg("session.fullScreen"),
    steps: actions.map((action) => describe(objectValue(action) ?? {})),
  };
}
