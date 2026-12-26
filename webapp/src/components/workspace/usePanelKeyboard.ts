import { useContext, useEffect, useRef, useState } from "react";
import { WorkspaceHidden } from "../../hooks/workspaceHidden";
import { matchesAltShift } from "../session/sessionShortcuts";
import { isInWorkspacePanel } from "./claimFocus";
import { plainKey, type PanelKeyMap, type PanelKeyRegistry } from "./panelKeys";
import { FULL_MODE_KEY } from "./panelViews";

/** Menus, dialogs and the comment box close on Escape themselves. */
const OPEN_LAYER = [
  '[role="menu"][data-state="open"]',
  '[role="dialog"][data-state="open"]',
  '[role="alertdialog"][data-state="open"]',
  '[role="listbox"][data-state="open"]',
  '[data-reply-selection="compose"]',
].join(", ");

function keepsEscape(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  // Programs in the terminal use Escape. A filled search field clears first.
  return target.closest(".xterm") !== null || (target instanceof HTMLInputElement && target.value !== "");
}

/**
 * Keys of the whole panel. They work while the focus is inside it, and in full
 * mode anywhere, because nothing else is on screen then.
 */
export function usePanelKeyboard({ full, onBack, onFull, keys }: {
  full: boolean;
  /** Escape: one step back. */
  onBack: () => void;
  /** Alt+Shift+F, from anywhere on the page. */
  onFull?: () => void;
  keys: PanelKeyMap;
}): PanelKeyRegistry {
  const hidden = useContext(WorkspaceHidden);
  const [registry] = useState<PanelKeyRegistry>(() => new Set());
  const latest = useRef({ full, onBack, onFull, keys });
  useEffect(() => {
    latest.current = { full, onBack, onFull, keys };
  });

  useEffect(() => {
    if (hidden) return;
    function reaches(event: KeyboardEvent) {
      const { target } = event;
      if (isInWorkspacePanel(target)) return true;
      return latest.current.full && (target === document.body || target === document.documentElement);
    }
    // Tooltips swallow Escape, so it is read before they see it.
    function onEarlyKey(event: KeyboardEvent) {
      if (latest.current.onFull && matchesAltShift(event, FULL_MODE_KEY)) {
        event.preventDefault();
        event.stopPropagation();
        latest.current.onFull();
        return;
      }
      if (event.key !== "Escape" || event.isComposing || !reaches(event)) return;
      if (keepsEscape(event.target) || document.querySelector(OPEN_LAYER)) return;
      event.preventDefault();
      event.stopPropagation();
      if (event.repeat) return;
      const [closeInside] = [...registry].flatMap((view) => view.current.escape ?? []);
      (closeInside ?? latest.current.onBack)();
    }
    function onKey(event: KeyboardEvent) {
      if (!reaches(event)) return;
      const key = plainKey(event);
      if (key === null) return;
      const handler = [...registry].reduce<(() => void) | undefined>(
        (found, view) => found ?? view.current[key],
        undefined,
      ) ?? latest.current.keys[key];
      if (!handler) return;
      event.preventDefault();
      handler();
    }
    window.addEventListener("keydown", onEarlyKey, true);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onEarlyKey, true);
      window.removeEventListener("keydown", onKey);
    };
  }, [hidden, registry]);

  return registry;
}
