import { type RefObject, useEffect, useSyncExternalStore } from "react";
import { create } from "zustand";
import { persist } from "zustand/middleware";

export type SidebarStore = {
  /** Pinned open: takes up layout space and is remembered across reloads. */
  isOpen: boolean;
  /** Opened by hover: floats over the page until the pointer leaves. */
  isPeeking: boolean;
  peek: () => void;
  toggle: () => void;
  open: () => void;
  close: () => void;
  setOpen: (next: boolean) => void;
};

export const useSidebarStore = create<SidebarStore>()(
  persist(
    (set) => ({
      isOpen: true,
      isPeeking: false,
      peek: () => set((state) => ({ isPeeking: !state.isOpen })),
      // While peeking, isOpen is still false, so toggling pins the sidebar open.
      toggle: () => set((state) => ({ isOpen: !state.isOpen, isPeeking: false })),
      open: () => set({ isOpen: true, isPeeking: false }),
      close: () => set({ isOpen: false, isPeeking: false }),
      setOpen: (next) => set({ isOpen: next, isPeeking: false }),
    }),
    {
      name: "pbi-agent.sidebar",
      version: 1,
      partialize: (state) => ({ isOpen: state.isOpen }),
    },
  ),
);

/** Next to a pinned sidebar, less than this leaves no usable page. The same limit is in tokens.css. */
const NARROW_WINDOW = "(width < 40rem)";

function watchWindow(onChange: () => void) {
  const query = window.matchMedia(NARROW_WINDOW);
  query.addEventListener("change", onChange);
  return () => query.removeEventListener("change", onChange);
}

const isNarrowWindow = () => window.matchMedia(NARROW_WINDOW).matches;

/**
 * Tells whether the pinned sidebar covers the page, as it does in a narrow
 * window. Going somewhere closes it then, so that the page shows.
 */
export function useSidebarCover(locationKey: string): boolean {
  const isOpen = useSidebarStore((state) => state.isOpen);
  const narrow = useSyncExternalStore(watchWindow, isNarrowWindow);
  useEffect(() => {
    if (isNarrowWindow()) useSidebarStore.getState().close();
  }, [locationKey]);
  return isOpen && narrow;
}

/**
 * Listen for Cmd/Ctrl+B globally and toggle the sidebar.
 *
 * The shortcut is intentionally routed through a single hook installed at
 * the AppShell level so every page (sessions, board, dashboard, ...) gets
 * the same behavior without duplicating listeners.
 */
export function useSidebarShortcut(enabled = true) {
  useEffect(() => {
    if (!enabled) return;
    function onKey(event: KeyboardEvent) {
      if (event.altKey || event.shiftKey) return;
      if (!(event.metaKey || event.ctrlKey)) return;
      if (event.key.toLowerCase() !== "b") return;
      event.preventDefault();
      useSidebarStore.getState().toggle();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [enabled]);
}

// Popovers also have the dialog role, but the sidebar does not open any.
const OPEN_LAYER_SELECTOR = ["menu", "dialog", "alertdialog"]
  .map((role) => `[role="${role}"][data-state="open"]:not([data-slot="popover-content"])`)
  .join(", ");

/** Close a hover-opened sidebar once the pointer is outside the given bounds. */
export function useSidebarPeekDismiss(boundsRef: RefObject<HTMLElement | null>) {
  const isPeeking = useSidebarStore((state) => state.isPeeking);
  useEffect(() => {
    if (!isPeeking) return;

    function dismiss() {
      // Closing would unmount a menu or dialog that was opened from the sidebar.
      if (document.querySelector(OPEN_LAYER_SELECTOR)) return;
      // Closing would discard an unsaved session title.
      if (document.querySelector("#app-sidebar [data-editing]")) return;
      useSidebarStore.getState().close();
    }

    // Compare positions, not targets: tooltips over the sidebar are portaled to body.
    function onPointer(event: PointerEvent) {
      const rect = boundsRef.current?.getBoundingClientRect();
      if (!rect) return;
      const inside =
        event.clientX >= rect.left && event.clientX < rect.right &&
        event.clientY >= rect.top && event.clientY < rect.bottom;
      if (!inside) dismiss();
    }

    const root = document.documentElement;
    document.addEventListener("pointermove", onPointer);
    // Entering an iframe sends no pointermove here, only pointerover.
    document.addEventListener("pointerover", onPointer);
    root.addEventListener("mouseleave", dismiss);
    return () => {
      document.removeEventListener("pointermove", onPointer);
      document.removeEventListener("pointerover", onPointer);
      root.removeEventListener("mouseleave", dismiss);
    };
  }, [isPeeking, boundsRef]);
}
