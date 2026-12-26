import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useTerminalStore } from "../terminal/terminalStore";
import type { WorkspaceFileReveal } from "./workspaceFileLinks";

export type PanelView = "files" | "changes" | "todo" | "tasks" | "terminal";

type PanelState = {
  /** The view in front, or null while the panel is closed. */
  view: PanelView | null;
  /** Covers the whole window instead of sitting next to the chat. */
  full: boolean;
  /** File that a link asked for. A new object asks again. */
  reveal: WorkspaceFileReveal | null;
};

const WIDTH = "--panel-width";

function whenStill(element: HTMLElement, done: () => void) {
  const animations = element.getAnimations?.() ?? [];
  let stale = false;
  void Promise.allSettled(animations.map((animation) => animation.finished)).then(() => {
    if (!stale) done();
  });
  return () => { stale = true; };
}

/**
 * Lets the panel slide in and out at a steady width, so its text never wraps on
 * the way. The outgoing view stays mounted until it is out of sight.
 */
export function usePanelSlide(view: PanelView | null) {
  const elementRef = useRef<HTMLDivElement>(null);
  const [renderedView, setRenderedView] = useState(view);
  if (view !== null && view !== renderedView) setRenderedView(view);
  const open = view !== null;
  const mounted = renderedView !== null;

  useLayoutEffect(() => {
    const element = elementRef.current;
    if (!mounted || !element) return;
    if (!open) {
      element.style.setProperty(WIDTH, `${element.offsetWidth}px`);
      return whenStill(element, () => setRenderedView(null));
    }
    const settle = () => element.style.removeProperty(WIDTH);
    let stop: (() => void) | undefined;
    // The column gets its size, and with it a transition, only after this frame.
    let frame = requestAnimationFrame(() => {
      frame = requestAnimationFrame(() => {
        stop = whenStill(element, settle);
      });
    });
    return () => {
      cancelAnimationFrame(frame);
      stop?.();
    };
  }, [open, mounted]);

  /** Called with the opening column and the share of the space it will take. */
  const prepare = useCallback((element: HTMLElement | null, percent: number) => {
    const group = element?.parentElement;
    if (!element || !group) return;
    const divider = (element.previousElementSibling as HTMLElement | null)?.offsetWidth ?? 0;
    if (group.clientWidth) element.style.setProperty(WIDTH, `${((group.clientWidth - divider) * percent) / 100}px`);
  }, []);

  return { renderedView, elementRef, prepare };
}

export function useSessionPanels() {
  const [{ view, full, reveal }, setState] = useState<PanelState>(() => ({
    view: useTerminalStore.getState().open ? "terminal" : null,
    full: false,
    reveal: null,
  }));
  const terminalRequested = useTerminalStore((state) => state.open);
  const requestTerminal = useTerminalStore((state) => state.setOpen);
  // Only react to an opening edge: switching views must still dismiss the terminal.
  const [previousRequest, setPreviousRequest] = useState(terminalRequested);
  if (previousRequest !== terminalRequested) {
    setPreviousRequest(terminalRequested);
    if (terminalRequested) setState((state) => ({ ...state, view: "terminal", full: state.view !== null && state.full }));
  }
  useEffect(() => {
    if (view !== "terminal" && useTerminalStore.getState().open) requestTerminal(false);
  }, [view, requestTerminal]);

  const show = useCallback((next: PanelView, { full: covers }: { full?: boolean } = {}) => {
    setState((state) => ({ ...state, view: next, full: covers ?? (state.view !== null && state.full) }));
  }, []);
  const close = useCallback(() => {
    // Full mode stays on while the panel fades out, and ends with the next opening.
    setState((state) => ({ ...state, view: null, reveal: null }));
  }, []);
  const toggle = useCallback((next: PanelView) => {
    setState((state) => (state.view === next
      ? { ...state, view: null, reveal: null }
      : { ...state, view: next, full: state.view !== null && state.full }));
  }, []);
  const setFull = useCallback((next: boolean) => {
    setState((state) => ({ ...state, full: next }));
  }, []);
  const showFile = useCallback((target: WorkspaceFileReveal, next: "files" | "changes" = "files") => {
    setState((state) => ({ view: next, reveal: target, full: state.view !== null && state.full }));
  }, []);

  return useMemo(
    () => ({ view, full, reveal, show, close, toggle, setFull, showFile }),
    [view, full, reveal, show, close, toggle, setFull, showFile],
  );
}
