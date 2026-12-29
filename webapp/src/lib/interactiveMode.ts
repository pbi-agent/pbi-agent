import { useSyncExternalStore } from "react";

const key = "pbi-agent.interactive-mode";
const listeners = new Set<() => void>();

function subscribe(listener: () => void) {
  listeners.add(listener);
  window.addEventListener("storage", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}

function readInteractiveMode() {
  return (window.localStorage.getItem(key) ?? "true") === "true";
}

export function useInteractiveMode() {
  return useSyncExternalStore(subscribe, readInteractiveMode);
}

export function setInteractiveMode(enabled: boolean) {
  window.localStorage.setItem(key, String(enabled));
  for (const listener of listeners) listener();
}

export function toggleInteractiveMode() {
  setInteractiveMode(!readInteractiveMode());
}
