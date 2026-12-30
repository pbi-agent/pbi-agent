import { useCallback, useEffect, useRef, type KeyboardEvent } from "react";
import type { PasteSnippet } from "../../lib/pasteSnippets";
import type { ReplySnippet } from "../../lib/replySnippets";
import type { PendingImage } from "./useComposerImages";

const DOUBLE_ESCAPE_WINDOW_MS = 500;

function isUndoKey(event: KeyboardEvent): boolean {
  if (event.ctrlKey === event.metaKey || event.shiftKey || event.altKey) return false;
  // Match the typed letter so AZERTY and QWERTZ work; use the key position only on non-Latin layouts.
  return event.key.toLowerCase() === "z" || (event.code === "KeyZ" && /^\P{ASCII}$/u.test(event.key));
}

/**
 * Escape removes a reply, double Escape a paste or file. Ctrl/Cmd+Z undoes
 * the latest attachment batch until the user types.
 */
export function useAttachmentKeys(
  pasteSnippets: PasteSnippet[],
  pendingImages: PendingImage[],
  removeAttachments: (ids: string[]) => void,
  input: string,
  replySnippets: ReplySnippet[],
) {
  /** Attached ids in order, one entry per reply, paste or file selection. */
  const batchesRef = useRef<string[][]>([]);
  const undoableCountRef = useRef(0);
  const lastEscapeAtRef = useRef<number | null>(null);

  // Any later draft change belongs to the browser's own undo again.
  const resetAttachmentUndo = useCallback(() => {
    undoableCountRef.current = 0;
  }, []);
  useEffect(resetAttachmentUndo, [input, resetAttachmentUndo]);

  const trackAttachments = useCallback((ids: string[]) => {
    if (ids.length === 0) return;
    batchesRef.current.push(ids);
    undoableCountRef.current += 1;
  }, []);

  const handleAttachmentKey = (event: KeyboardEvent<HTMLTextAreaElement>): boolean => {
    if (event.nativeEvent.isComposing) return false;
    const attached = new Set([...pasteSnippets, ...pendingImages, ...replySnippets].map((item) => item.id));

    if (event.key === "Escape") {
      const newest = batchesRef.current.flat().findLast((id) => attached.has(id));
      if (event.repeat || !newest) return false;
      const now = Date.now();
      const previous = lastEscapeAtRef.current;
      const isReply = replySnippets.some((reply) => reply.id === newest);
      if (!isReply && (previous === null || now - previous > DOUBLE_ESCAPE_WINDOW_MS)) {
        lastEscapeAtRef.current = now;
        return false;
      }
      lastEscapeAtRef.current = null;
      event.preventDefault();
      removeAttachments([newest]);
      return true;
    }
    lastEscapeAtRef.current = null;

    if (!isUndoKey(event) || undoableCountRef.current === 0) return false;
    // A previous Escape or remove button may have emptied a batch.
    while (undoableCountRef.current > 0) {
      undoableCountRef.current -= 1;
      const batch = batchesRef.current.pop()?.filter((id) => attached.has(id));
      if (!batch?.length) continue;
      event.preventDefault();
      removeAttachments(batch);
      return true;
    }
    return false;
  };

  return { trackAttachments, handleAttachmentKey, resetAttachmentUndo };
}
