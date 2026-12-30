import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  runTerminalSnippet,
  terminalSocketUrl,
  useTerminalStore,
} from "./terminalStore";

describe("terminalStore", () => {
  beforeEach(() => {
    useTerminalStore.setState({ open: false, terminalIds: {}, pendingRun: null });
  });

  it("opens the terminal and queues a snippet run", () => {
    useTerminalStore.getState().runCommand("echo hi");
    const state = useTerminalStore.getState();
    expect(state.open).toBe(true);
    expect(state.pendingRun?.command).toBe("echo hi");
    state.consumeRun(state.pendingRun!.id);
    expect(useTerminalStore.getState().pendingRun).toBeNull();
  });

  it("builds websocket urls", () => {
    expect(
      terminalSocketUrl({ protocol: "https:", host: "h:1" }, { folder: "/a b", terminalId: "t1", cols: 80, rows: 24 }),
    ).toBe("wss://h:1/api/terminals/ws?cols=80&rows=24&folder=%2Fa+b&terminal_id=t1");
    expect(
      terminalSocketUrl({ protocol: "http:", host: "h" }, { folder: null, terminalId: null, cols: 1, rows: 2 }),
    ).toBe("ws://h/api/terminals/ws?cols=1&rows=2");
  });
});

describe("runTerminalSnippet", () => {
  function setup(bracketedPasteMode = false) {
    const listeners = new Set<() => void>();
    const term = {
      modes: { bracketedPasteMode },
      onWriteParsed: (listener: () => void) => {
        listeners.add(listener);
        return { dispose: () => listeners.delete(listener) };
      },
      input: vi.fn(),
      paste: vi.fn(),
    };
    return {
      term,
      sent: vi.fn(),
      enablePaste: () => {
        term.modes.bracketedPasteMode = true;
        listeners.forEach((listener) => listener());
      },
    };
  }

  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); });

  it("submits single lines immediately without paste", () => {
    const { term, sent } = setup();
    runTerminalSnippet(term, "echo hi\n", sent);
    expect(term.input).toHaveBeenCalledWith("echo hi\r");
    expect(term.paste).not.toHaveBeenCalled();
    expect(sent).toHaveBeenCalledOnce();
  });

  it.each([true, false])("pastes a large heredoc intact before Enter (initial mode %s)", (enabled) => {
    const { term, sent, enablePaste } = setup(enabled);
    const script = `cat <<'EOF'\n${'{"book":"hello"}\n'.repeat(512)}EOF`;
    runTerminalSnippet(term, script + "\n", sent);
    if (!enabled) {
      expect(term.paste).not.toHaveBeenCalled();
      enablePaste();
    }
    expect(term.paste).toHaveBeenCalledWith(script);
    expect(term.input).toHaveBeenCalledWith("\r");
    expect(term.paste).toHaveBeenCalledBefore(term.input);
    vi.runAllTimers();
    expect(sent).toHaveBeenCalledOnce();
  });

  it("falls back to xterm's plain paste for shells without bracketed paste", () => {
    const { term, sent, enablePaste } = setup();
    runTerminalSnippet(term, "a\r\nb\n", sent);
    vi.runAllTimers();
    expect(term.paste).toHaveBeenCalledWith("a\r\nb");
    expect(term.input).toHaveBeenCalledWith("\r");
    enablePaste();
    expect(sent).toHaveBeenCalledOnce();
  });

  it("cancels a pending paste on teardown", () => {
    const { term, sent, enablePaste } = setup();
    const cancel = runTerminalSnippet(term, "a\nb", sent);
    cancel?.();
    enablePaste();
    vi.runAllTimers();
    expect(term.paste).not.toHaveBeenCalled();
    expect(sent).not.toHaveBeenCalled();
  });
});
