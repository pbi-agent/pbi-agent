import { useCallback, useEffect, useRef, type Dispatch, type KeyboardEvent, type SetStateAction } from "react";
import type { PasteSnippet } from "../../lib/pasteSnippets";
import type { ReplySnippet } from "../../lib/replySnippets";

const DOUBLE_ESCAPE_WINDOW_MS = 500;

function isUndoKey(event: KeyboardEvent): boolean {
  if (event.ctrlKey === event.metaKey || event.shiftKey || event.altKey) return false;
  // Match the typed letter so AZERTY and QWERTZ work; use the key position only on non-Latin layouts.
  return event.key.toLowerCase() === "z" || (event.code === "KeyZ" && /^\P{ASCII}$/u.test(event.key));
}

/** Double Escape removes the last pasted snippet; Ctrl/Cmd+Z removes it right after the paste. */
export function usePasteSnippetKeys(
  pasteSnippets: PasteSnippet[],
  setPasteSnippets: Dispatch<SetStateAction<PasteSnippet[]>>,
  input: string,
  pendingImages: readonly unknown[],
  replySnippets: ReplySnippet[],
) {
  const undoableIdsRef = useRef<string[]>([]);
  const lastEscapeAtRef = useRef<number | null>(null);

  // Any later draft change belongs to the browser's own undo again.
  useEffect(() => {
    undoableIdsRef.current = [];
  }, [input, pendingImages, replySnippets]);

  const addPasteSnippet = useCallback((content: string) => {
    const id = `paste-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    undoableIdsRef.current.push(id);
    setPasteSnippets((current) => [...current, { id, content }]);
  }, [setPasteSnippets]);

  const handlePasteSnippetKey = (event: KeyboardEvent<HTMLTextAreaElement>): boolean => {
    if (event.nativeEvent.isComposing) return false;
    const last = pasteSnippets.at(-1);

    if (event.key === "Escape") {
      if (event.repeat || !last) return false;
      const now = Date.now();
      const previous = lastEscapeAtRef.current;
      if (previous === null || now - previous > DOUBLE_ESCAPE_WINDOW_MS) {
        lastEscapeAtRef.current = now;
        return false;
      }
      lastEscapeAtRef.current = null;
      event.preventDefault();
      setPasteSnippets((current) => current.filter((item) => item.id !== last.id));
      return true;
    }
    lastEscapeAtRef.current = null;

    if (!isUndoKey(event) || !last || undoableIdsRef.current.at(-1) !== last.id) return false;
    event.preventDefault();
    undoableIdsRef.current.pop();
    setPasteSnippets((current) => current.filter((item) => item.id !== last.id));
    return true;
  };

  return { addPasteSnippet, handlePasteSnippetKey };
}
