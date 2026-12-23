import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { useTerminalStore } from "../terminal/terminalStore";
import { type WorkspaceFileReveal } from "./workspaceFileLinks";

type SidePanel = "files" | WorkspaceFileReveal | "background" | "terminal" | "todo" | null;

// Keep the outgoing view mounted only while its width is transitioning.
export function useSidePanelTransition(visiblePanel: SidePanel) {
  const elementRef = useRef<HTMLDivElement>(null);
  const [renderedPanel, setRenderedPanel] = useState(visiblePanel);
  if (visiblePanel !== null && visiblePanel !== renderedPanel) {
    setRenderedPanel(visiblePanel);
  }

  useLayoutEffect(() => {
    if (visiblePanel !== null || renderedPanel === null) return;
    const animations = elementRef.current?.getAnimations?.() ?? [];
    let cancelled = false;
    void Promise.allSettled(animations.map(animation => animation.finished)).then(() => {
      if (!cancelled) setRenderedPanel(null);
    });
    return () => { cancelled = true; };
  }, [visiblePanel, renderedPanel]);

  return { renderedPanel, elementRef };
}

export function isFilesSidePanel(panel: SidePanel): boolean {
  return panel === "files" || (panel !== null && typeof panel === "object");
}

export function useSessionPanels() {
  const [sidePanel, setSidePanel] = useState<SidePanel>(
    () => (useTerminalStore.getState().open ? "terminal" : null),
  );
  const fileTreeOpen = isFilesSidePanel(sidePanel);
  const backgroundPanelOpen = sidePanel === "background";
  const terminalPanelOpen = sidePanel === "terminal";
  const todoPanelOpen = sidePanel === "todo";
  const terminalRequestedOpen = useTerminalStore((state) => state.open);
  const setTerminalRequestedOpen = useTerminalStore((state) => state.setOpen);
  // Only react to an opening edge: switching panels must still dismiss the terminal.
  const [previousRequest, setPreviousRequest] = useState(terminalRequestedOpen);
  if (previousRequest !== terminalRequestedOpen) {
    setPreviousRequest(terminalRequestedOpen);
    if (terminalRequestedOpen) setSidePanel("terminal");
  }
  useEffect(() => {
    if (sidePanel !== "terminal" && useTerminalStore.getState().open) {
      setTerminalRequestedOpen(false);
    }
  }, [sidePanel, setTerminalRequestedOpen]);
  const setFileTreeOpen = useCallback(
    (next: boolean | ((current: boolean) => boolean)) => {
      setSidePanel((current) => {
        const isOpen = isFilesSidePanel(current);
        const open = typeof next === "function" ? next(isOpen) : next;
        return open === isOpen ? current : open ? "files" : null;
      });
    },
    [],
  );

  return {
    sidePanel, setSidePanel, fileTreeOpen, backgroundPanelOpen,
    terminalPanelOpen, todoPanelOpen, setFileTreeOpen,
  };
}
