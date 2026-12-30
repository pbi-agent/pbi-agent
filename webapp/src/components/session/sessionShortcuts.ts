const APPLE_PLATFORM =
  typeof navigator !== "undefined" && /Mac|iP(hone|od|ad)/.test(navigator.platform);

/** A shortcut as shown to the user, and as announced by `aria-keyshortcuts`. */
type Shortcut = { hint: string; keys: string };

export const INTERACTIVE_SHORTCUT: Shortcut = { hint: APPLE_PLATFORM ? "⇧Tab" : "Shift+Tab", keys: "Shift+Tab" };

export function altShiftShortcut(key: string): Shortcut {
  const keys = `Alt+Shift+${key}`;
  return { hint: APPLE_PLATFORM ? `⌥⇧${key}` : keys, keys };
}

/** True for Alt+Shift and a letter, wherever the layout puts special characters. */
export function matchesAltShift(event: KeyboardEvent, key: string): boolean {
  const letter = key.toLowerCase();
  return (
    (event.key.toLowerCase() === letter || event.code.toLowerCase() === `key${letter}`)
    && event.altKey
    && event.shiftKey
    && !event.repeat
    && !event.ctrlKey
    && !event.metaKey
  );
}

const HISTORY_KEY = "H";

// Some Mac shortcuts intercept Option+Shift+H before the browser sees it.
export const TOOL_HISTORY_SHORTCUT: Shortcut = APPLE_PLATFORM
  ? { hint: `⌃⇧${HISTORY_KEY}`, keys: `Control+Shift+${HISTORY_KEY}` }
  : altShiftShortcut(HISTORY_KEY);

export function matchesToolHistory(event: KeyboardEvent): boolean {
  return matchesAltShift(event, HISTORY_KEY) || (
    APPLE_PLATFORM && event.ctrlKey && event.shiftKey && !event.altKey && !event.metaKey
    && !event.repeat && (event.code === `Key${HISTORY_KEY}` || event.key.toUpperCase() === HISTORY_KEY)
  );
}

/** Command on Apple keyboards, Control elsewhere. */
export function modifierShortcut(key: string, sign = key): Shortcut {
  return APPLE_PLATFORM ? { hint: `⌘${sign}`, keys: `Meta+${key}` } : { hint: `Ctrl+${sign}`, keys: `Control+${key}` };
}
