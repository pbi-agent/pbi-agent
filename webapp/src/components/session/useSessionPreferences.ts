import { WorkspaceHidden } from "../../hooks/workspaceHidden";
import { useContext, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useBranchSwitcher } from "../workspace/switcherPlace";
import { FULL_MODE_KEY, PANEL_VIEWS } from "../workspace/panelViews";
import { matchesAltShift } from "./sessionShortcuts";
import type { PanelView, useSessionPanels } from "./useSessionPanels";

export function useSessionPreferences(isSubAgentRoute: boolean) {
  const hidden = useContext(WorkspaceHidden);
  const [interactiveMode, setInteractiveMode] = useState(() =>
    (window.localStorage.getItem("pbi-agent.interactive-mode") ?? "true") === "true",
  );
  const [includeToolHistory, setIncludeToolHistory] = useState(() =>
    window.localStorage.getItem("pbi-agent.include-tool-history") === "true",
  );
  useEffect(() => {
    window.localStorage.setItem("pbi-agent.interactive-mode", String(interactiveMode));
  }, [interactiveMode]);

  useEffect(() => {
    window.localStorage.setItem(
      "pbi-agent.include-tool-history",
      String(includeToolHistory),
    );
  }, [includeToolHistory]);

  useEffect(() => {
    if (hidden || isSubAgentRoute) return undefined;

    const handleBehaviorShortcut = (event: KeyboardEvent) => {
      if (
        event.key === "Tab"
        && event.shiftKey
        && !event.repeat
        && !event.ctrlKey
        && !event.metaKey
        && !event.altKey
      ) {
        event.preventDefault();
        setInteractiveMode((current) => !current);
        return;
      }

      if (!matchesAltShift(event, "h")) return;
      event.preventDefault();
      setIncludeToolHistory((current) => !current);
    };

    window.addEventListener("keydown", handleBehaviorShortcut, true);
    return () => {
      window.removeEventListener("keydown", handleBehaviorShortcut, true);
    };
  }, [hidden, isSubAgentRoute]);

  return { interactiveMode, setInteractiveMode, includeToolHistory, setIncludeToolHistory };
}

export function useSessionNavigationShortcuts(
  { view, full, toggle, show }: ReturnType<typeof useSessionPanels>,
  views: readonly PanelView[],
) {
  const navigate = useNavigate();
  const hidden = useContext(WorkspaceHidden);
  useEffect(() => {
    if (hidden) return;
    const handlePanelShortcut = (event: KeyboardEvent) => {
      const next = views.find((id) => matchesAltShift(event, PANEL_VIEWS[id].key));
      if (next) {
        event.preventDefault();
        toggle(next);
      } else if (matchesAltShift(event, "G")) {
        event.preventDefault();
        // While the panel covers the chat, the branch shows with the changes.
        const covered = view !== null && full;
        if (covered) show("changes");
        const { place, open, close } = useBranchSwitcher.getState();
        if (place === null) open(covered ? "panel" : "chat");
        else close();
      } else if (view === null && matchesAltShift(event, FULL_MODE_KEY)) {
        // An open panel handles this key itself.
        event.preventDefault();
        show("files", { full: true });
      }
    };

    window.addEventListener("keydown", handlePanelShortcut, true);
    return () => {
      window.removeEventListener("keydown", handlePanelShortcut, true);
    };
  }, [full, hidden, show, toggle, view, views]);

  useEffect(() => {
    if (hidden) return;
    const handleNewSessionShortcut = (event: KeyboardEvent) => {
      if (
        event.key.toLowerCase() !== "o"
        || !event.ctrlKey
        || !event.shiftKey
        || event.repeat
        || event.metaKey
        || event.altKey
      ) {
        return;
      }

      event.preventDefault();
      void navigate("/sessions");
    };

    window.addEventListener("keydown", handleNewSessionShortcut, true);
    return () => {
      window.removeEventListener("keydown", handleNewSessionShortcut, true);
    };
  }, [hidden, navigate]);
}
