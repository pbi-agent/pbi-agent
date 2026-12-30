import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import { useEffect, useRef, useState } from "react";
import { Terminal } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import "@xterm/xterm/css/xterm.css";
import { RotateCcwIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { StatusLineGroup } from "../ui/status-line";
import { PanelAction, PanelStatus, PanelWell } from "../workspace/PanelParts";
import {
  runTerminalSnippet,
  terminalSocketUrl,
  useTerminalStore,
} from "./terminalStore";

type Status = "connecting" | "connected" | "disconnected" | "exited";

const STATUS_LABEL: Record<Status, string> = {
  get connecting() { return msg("other.connecting"); },
  get connected() { return msg("common.connected"); },
  get disconnected() { return msg("other.disconnected"); },
  get exited() { return msg("other.exited"); },
};

const STATUS_CLASS: Record<Status, string> = {
  connecting: "bg-usage-amber motion-safe:animate-pulse",
  connected: "bg-(--color-success)",
  disconnected: "bg-destructive",
  exited: "bg-usage-amber",
};

function cssVar(name: string, fallback: string): string {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

function terminalTheme() {
  return {
    background: cssVar("--background", "#000000"),
    foreground: cssVar("--foreground", "#ffffff"),
    cursor: cssVar("--foreground", "#ffffff"),
  };
}

/** Stays connected while another view of the panel is in front. */
export function TerminalPanel({ folder, active = true }: { folder: string | null; active?: boolean }) {
  const { t } = useTranslation("ui");
  const containerRef = useRef<HTMLDivElement | null>(null);
  const socketRef = useRef<WebSocket | null>(null);
  const terminalRef = useRef<Terminal | null>(null);
  const [status, setStatus] = useState<Status>("connecting");
  const [generation, setGeneration] = useState(0);
  const pendingRun = useTerminalStore((state) => state.pendingRun);
  const consumeRun = useTerminalStore((state) => state.consumeRun);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    const term = new Terminal({
      cursorBlink: true,
      convertEol: false,
      fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",
      fontSize: 13,
      // Extra line height keeps descenders (g, p, y) from being clipped by
      // the fixed-height rows of the xterm renderer.
      lineHeight: 1.25,
      scrollback: 5000,
      theme: terminalTheme(),
    });
    const fit = new FitAddon();
    term.loadAddon(fit);
    term.open(container);
    try {
      fit.fit();
    } catch {
      // container not measurable yet (e.g. jsdom)
    }

    const terminalId = useTerminalStore.getState().terminalIds[folder ?? ""] ?? null;
    const socket = new WebSocket(
      terminalSocketUrl(window.location, {
        folder,
        terminalId,
        cols: term.cols,
        rows: term.rows,
      }),
    );
    socket.binaryType = "arraybuffer";
    socketRef.current = socket;

    const send = (payload: Record<string, unknown>) => {
      if (socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify(payload));
    };

    socket.onmessage = (event: MessageEvent) => {
      if (typeof event.data === "string") {
        const message = JSON.parse(event.data) as {
          type: string;
          terminal_id?: string;
          code?: number | null;
          message?: string;
        };
        if (message.type === "ready" && message.terminal_id) {
          useTerminalStore.getState().setTerminalId(folder, message.terminal_id);
          setStatus("connected");
        } else if (message.type === "exit") {
          setStatus("exited");
          useTerminalStore.getState().setTerminalId(folder, null);
          term.write(`\r\n${msg("other.processExited", { value0: message.code != null ? ` ${msg("other.withCode", { value0: message.code })}` : "" })}\r\n`);
        } else if (message.type === "error") {
          term.write(`\r\n${msg("other.terminalError", { value0: message.message ?? msg("other.unknown") })}\r\n`);
        }
        return;
      }
      term.write(new Uint8Array(event.data as ArrayBuffer));
    };
    socket.onclose = () => {
      setStatus((current) => (current === "exited" ? current : "disconnected"));
    };

    const dataSub = term.onData((data) => send({ type: "input", data }));
    const resizeSub = term.onResize(({ cols, rows }) => send({ type: "resize", cols, rows }));
    const observer = typeof ResizeObserver === "undefined"
      ? null
      : new ResizeObserver(() => {
          try {
            fit.fit();
          } catch {
            // ignore
          }
        });
    observer?.observe(container);
    terminalRef.current = term;
    term.focus();
    // The page theme can change while the terminal is open.
    const themes = new MutationObserver(() => { term.options.theme = terminalTheme(); });
    themes.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme", "class"] });

    return () => {
      observer?.disconnect();
      themes.disconnect();
      dataSub.dispose();
      resizeSub.dispose();
      socket.onclose = null;
      socket.close();
      socketRef.current = null;
      terminalRef.current = null;
      term.dispose();
    };
  }, [folder, generation]);

  useEffect(() => {
    if (active) terminalRef.current?.focus();
  }, [active]);

  // Run snippets requested from elsewhere in the UI once connected.
  useEffect(() => {
    if (!pendingRun || status !== "connected") return;
    const socket = socketRef.current;
    if (!socket || socket.readyState !== WebSocket.OPEN) return;
    const term = terminalRef.current;
    if (!term) return;
    return runTerminalSnippet(term, pendingRun.command, () => consumeRun(pendingRun.id));
  }, [pendingRun, status, consumeRun, folder, generation]);

  const restart = () => {
    const socket = socketRef.current;
    if (socket && socket.readyState === WebSocket.OPEN && status !== "exited") {
      socket.send(JSON.stringify({ type: "close" }));
    }
    useTerminalStore.getState().setTerminalId(folder, null);
    setStatus("connecting");
    setGeneration((value) => value + 1);
  };

  return (
    <>
      <PanelWell>
        <div className="min-h-0 min-w-0 flex-1 p-2">
          <div ref={containerRef} data-terminal-container="" className="size-full" />
        </div>
      </PanelWell>
      <PanelStatus>
        <StatusLineGroup aria-label="Terminal">
          <span className="flex items-center gap-2 px-2" data-terminal-status={status}>
            <span aria-hidden="true" className={cn("size-1.5 rounded-full", STATUS_CLASS[status])} />
            {STATUS_LABEL[status]}
          </span>
        </StatusLineGroup>
        <PanelAction
          icon={RotateCcwIcon}
          label={status === "connected" ? t("other.restartTerminal") : t("other.reconnectTerminal")}
          onClick={status === "disconnected" ? () => {
            setStatus("connecting");
            setGeneration((v) => v + 1);
          } : restart}
        />
      </PanelStatus>
    </>
  );
}
