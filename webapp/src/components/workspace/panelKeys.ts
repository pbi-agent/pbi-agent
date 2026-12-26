import { createContext, useContext, useEffect, useRef, type RefObject } from "react";

/** Handlers by key, such as `j` or `shift+j`. */
export type PanelKeyMap = Record<string, () => void>;

export type PanelKeyRegistry = Set<RefObject<PanelKeyMap>>;

export const PanelKeys = createContext<PanelKeyRegistry | null>(null);

const TYPING = "input, textarea, select, [contenteditable='true'], .xterm";

function isTyping(target: EventTarget | null): boolean {
  return target instanceof Element && target.closest(TYPING) !== null;
}

/** Name of a key pressed on its own, or null when it types text or belongs to the browser. */
export function plainKey(event: KeyboardEvent): string | null {
  if (event.defaultPrevented || event.isComposing || event.ctrlKey || event.metaKey || event.altKey) return null;
  if (isTyping(event.target)) return null;
  const key = event.key.toLowerCase();
  // Some layouts need Shift for signs like `/`, so it only counts for letters.
  return event.shiftKey && /^[a-z]$/.test(key) ? `shift+${key}` : key;
}

/** Keys that work anywhere in the panel while the calling view is in front. */
export function usePanelKeys(keys: PanelKeyMap): void {
  const registry = useContext(PanelKeys);
  const latest = useRef(keys);
  useEffect(() => {
    latest.current = keys;
  });
  useEffect(() => {
    registry?.add(latest);
    return () => {
      registry?.delete(latest);
    };
  }, [registry]);
}
