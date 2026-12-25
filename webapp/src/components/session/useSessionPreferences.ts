import { WorkspaceHidden } from "../../hooks/workspaceHidden";
import { useContext, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import type { useSessionPanels } from "./useSessionPanels";

function matchesAltShiftShortcut(event: KeyboardEvent, key: string): boolean {
  const normalizedKey = key.toLowerCase();
  const keyMatches =
    event.key.toLowerCase() === normalizedKey
    || event.code.toLowerCase() === `key${normalizedKey}`;
  return (
    keyMatches
    && event.altKey
    && event.shiftKey
    && !event.repeat
    && !event.ctrlKey
    && !event.metaKey
  );
}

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

      if (!matchesAltShiftShortcut(event, "h")) return;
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

export function useSessionNavigationShortcuts({ setSidePanel, setFileTreeOpen }: ReturnType<typeof useSessionPanels>) {
  const navigate = useNavigate();
  const hidden = useContext(WorkspaceHidden);
  useEffect(() => {
    if (hidden) return;
    const handleWorkspaceExplorerShortcut = (event: KeyboardEvent) => {
      if (!matchesAltShiftShortcut(event, "e")) return;

      event.preventDefault();
      setFileTreeOpen((current) => !current);
    };

    window.addEventListener("keydown", handleWorkspaceExplorerShortcut, true);
    return () => {
      window.removeEventListener("keydown", handleWorkspaceExplorerShortcut, true);
    };
  }, [hidden, setFileTreeOpen]);

  useEffect(() => {
    if (hidden) return;
    const handleTodoShortcut = (event: KeyboardEvent) => {
      if (!matchesAltShiftShortcut(event, "t")) return;

      event.preventDefault();
      setSidePanel((current) => (current === "todo" ? null : "todo"));
    };

    window.addEventListener("keydown", handleTodoShortcut, true);
    return () => {
      window.removeEventListener("keydown", handleTodoShortcut, true);
    };
  }, [hidden, setSidePanel]);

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
