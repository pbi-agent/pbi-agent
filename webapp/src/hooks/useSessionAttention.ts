import { createContext, useCallback, useEffect, useRef, useState } from "react";
import { useMatch } from "react-router-dom";
import { shouldNotifyForWindowState } from "../lib/notificationEffects";
import type { WebEventOf } from "../types";

const empty: ReadonlySet<string> = new Set();
export const SessionAttentionContext = createContext(empty);

export function useSessionAttention(workspaceKey?: string) {
  const chatId = useMatch("/sessions/:sessionId")?.params.sessionId;
  const [state, setState] = useState({ workspaceKey, unread: empty });

  const channel = useRef<BroadcastChannel | null>(null);
  const latest = useRef(new Map<string, number>());
  const seen = useRef(new Map<string, number>());

  const mark = useCallback((id: string, unread: boolean) => {
    setState((previous) => {
      const current = previous.workspaceKey === workspaceKey ? previous.unread : empty;
      if (current.has(id) === unread) return previous;
      const next = new Set(current);
      if (unread) next.add(id);
      else next.delete(id);
      return { workspaceKey, unread: next };
    });
  }, [workspaceKey]);

  useEffect(() => {
    latest.current.clear();
    seen.current.clear();
    if (!workspaceKey || typeof BroadcastChannel === "undefined") return;
    const tabs = new BroadcastChannel(`pbi:session-attention:${workspaceKey}`);
    channel.current = tabs;
    tabs.onmessage = ({ data: { id, seq } }: MessageEvent<{ id: string; seq: number }>) => {
      // A focused tab can receive the SSE event before or after this tab.
      // Remember early acknowledgments, but never clear a newer completion.
      if (seq) {
        seen.current.set(id, Math.max(seq, seen.current.get(id) ?? 0));
        if (seq < (latest.current.get(id) ?? 0)) return;
      }
      mark(id, false);
    };
    return () => {
      tabs.close();
      channel.current = null;
    };
  }, [workspaceKey, mark]);

  const acknowledge = useCallback((id: string) => {
    // A newly opened chat may predate this tab's event subscription.
    channel.current?.postMessage({ id, seq: latest.current.get(id) ?? 0 });
    mark(id, false);
  }, [mark]);

  function onTurnActivity({ payload, seq }: WebEventOf<"turn_activity">) {
    const id = payload.session_id;
    if (!id) return;
    const finished = payload.activity === "completed";
    latest.current.set(id, seq);
    if (finished && id === chatId && !shouldNotifyForWindowState()) {
      acknowledge(id);
    } else {
      mark(id, finished && seq > (seen.current.get(id) ?? 0));
    }
  }

  useEffect(() => {
    if (!chatId) return;
    const onFocus = () => {
      if (!shouldNotifyForWindowState()) acknowledge(chatId);
    };
    onFocus();
    window.addEventListener("focus", onFocus);
    document.addEventListener("visibilitychange", onFocus);
    return () => {
      window.removeEventListener("focus", onFocus);
      document.removeEventListener("visibilitychange", onFocus);
    };
  }, [chatId, acknowledge]);

  return { unread: state.workspaceKey === workspaceKey ? state.unread : empty, onTurnActivity };
}
