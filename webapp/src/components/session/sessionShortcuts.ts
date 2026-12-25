const APPLE_PLATFORM =
  typeof navigator !== "undefined" && /Mac|iP(hone|od|ad)/.test(navigator.platform);

/** A shortcut as shown to the user, and as announced by `aria-keyshortcuts`. */
type Shortcut = { hint: string; keys: string };

export const INTERACTIVE_SHORTCUT: Shortcut = { hint: APPLE_PLATFORM ? "⇧Tab" : "Shift+Tab", keys: "Shift+Tab" };

export function altShiftShortcut(key: string): Shortcut {
  const keys = `Alt+Shift+${key}`;
  return { hint: APPLE_PLATFORM ? `⌥⇧${key}` : keys, keys };
}
