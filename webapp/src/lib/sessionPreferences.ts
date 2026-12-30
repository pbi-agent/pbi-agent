import { useSyncExternalStore } from "react";

const listeners = new Set<() => void>();

function subscribe(listener: () => void) {
  listeners.add(listener);
  window.addEventListener("storage", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}

function booleanPreference(key: string, fallback: boolean) {
  function read() {
    return (window.localStorage.getItem(key) ?? String(fallback)) === "true";
  }

  function set(enabled: boolean) {
    window.localStorage.setItem(key, String(enabled));
    for (const listener of listeners) listener();
  }

  return {
    useValue: () => useSyncExternalStore(subscribe, read),
    set,
    toggle: () => set(!read()),
  };
}

export const interactiveMode = booleanPreference("pbi-agent.interactive-mode", true);
export const toolHistory = booleanPreference("pbi-agent.include-tool-history", false);
