import type { Terminal } from "@xterm/xterm";
import { create } from "zustand";

export type TerminalRunRequest = { id: number; command: string };

type TerminalStore = {
  open: boolean;
  /** The running shell of each folder. */
  terminalIds: Record<string, string | null>;
  pendingRun: TerminalRunRequest | null;
  setOpen: (open: boolean) => void;
  setTerminalId: (folder: string | null, terminalId: string | null) => void;
  runCommand: (command: string) => void;
  consumeRun: (id: number) => void;
};

let nextRunId = 1;

export const SHELL_SNIPPET_LANGUAGES = new Set([
  "bash",
  "sh",
  "shell",
  "zsh",
  "console",
  "shellscript",
]);

export const useTerminalStore = create<TerminalStore>((set) => ({
  open: false,
  terminalIds: {},
  pendingRun: null,
  setOpen: (open) => set({ open }),
  setTerminalId: (folder, terminalId) =>
    set(({ terminalIds }) => ({ terminalIds: { ...terminalIds, [folder ?? ""]: terminalId } })),
  runCommand: (command) =>
    set({ open: true, pendingRun: { id: nextRunId++, command } }),
  consumeRun: (id) =>
    set((state) => (state.pendingRun?.id === id ? { pendingRun: null } : state)),
}));

export function runTerminalSnippet(
  term: Pick<Terminal, "onWriteParsed" | "paste" | "input"> & { modes: { bracketedPasteMode: boolean } },
  command: string,
  onSent: () => void,
) {
  const text = command.trimEnd();
  if (!/[\r\n]/.test(text)) {
    term.input(`${text}\r`);
    onSent();
    return;
  }

  const submit = () => {
    term.paste(text);
    term.input("\r"); // Submit outside the paste delimiters.
    onSent();
  };
  if (term.modes.bracketedPasteMode) {
    submit();
    return;
  }

  // WebSocket ready precedes scrollback and shell startup. Give xterm time
  // to parse the prompt's mode switch; plain shells fall back to raw paste.
  const parsed = term.onWriteParsed(() => {
    if (term.modes.bracketedPasteMode) finish();
  });
  const timer = setTimeout(finish, 1000);
  function cancel() {
    parsed.dispose();
    clearTimeout(timer);
  }
  function finish() {
    cancel();
    submit();
  }
  return cancel;
}

export function terminalSocketUrl(
  location: Pick<Location, "protocol" | "host">,
  params: { folder: string | null; terminalId: string | null; cols: number; rows: number },
): string {
  const protocol = location.protocol === "https:" ? "wss:" : "ws:";
  const search = new URLSearchParams({
    cols: String(params.cols),
    rows: String(params.rows),
  });
  if (params.folder !== null) search.set("folder", params.folder);
  if (params.terminalId) search.set("terminal_id", params.terminalId);
  return `${protocol}//${location.host}/api/terminals/ws?${search.toString()}`;
}
