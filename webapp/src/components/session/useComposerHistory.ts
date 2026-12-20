import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";

export function useComposerHistory(
  inputHistory: string[],
  input: string,
  imageCount: number,
  applyInputState: (text: string, cursor: number) => void,
) {
  const [historyIndex, setHistoryIndex] = useState<number | null>(null);
  const [historyDraft, setHistoryDraft] = useState<string | null>(null);
  const resetHistoryBrowsing = useCallback(() => {
    setHistoryIndex(null);
    setHistoryDraft(null);
  }, []);

  const applyHistoryInput = useCallback(
    (text: string, exit = false) => {
      if (exit) resetHistoryBrowsing();
      applyInputState(text, text.length);
    },
    [applyInputState, resetHistoryBrowsing],
  );

  const inputHistorySignature = useMemo(() => JSON.stringify(inputHistory), [inputHistory]);
  const inputHistorySignatureRef = useRef(inputHistorySignature);

  useEffect(() => {
    if (inputHistorySignatureRef.current === inputHistorySignature) {
      return undefined;
    }

    inputHistorySignatureRef.current = inputHistorySignature;
    if (historyIndex === null && historyDraft === null) {
      return undefined;
    }

    const timeoutId = window.setTimeout(() => {
      if (historyIndex !== null) {
        applyHistoryInput(historyDraft ?? "", true);
        return;
      }
      resetHistoryBrowsing();
    }, 0);
    return () => window.clearTimeout(timeoutId);
  }, [
    applyHistoryInput,
    historyDraft,
    historyIndex,
    inputHistorySignature,
    resetHistoryBrowsing,
  ]);

  const handleHistoryKey = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    const historyMatchesCurrentInput = inputHistorySignatureRef.current === inputHistorySignature;
    const activeHistoryIndex = historyMatchesCurrentInput ? historyIndex : null;
    if (event.key === "ArrowUp" && inputHistory.length > 0 && imageCount === 0) {
      const element = event.currentTarget;
      const selectionStart = element.selectionStart ?? 0;
      const cursorIsOnFirstLine = element.value.lastIndexOf("\n", Math.max(0, selectionStart - 1)) === -1;
      if (activeHistoryIndex !== null || input.length === 0 || cursorIsOnFirstLine) {
        event.preventDefault();
        const nextIndex = activeHistoryIndex === null
          ? inputHistory.length - 1
          : Math.max(0, activeHistoryIndex - 1);
        if (activeHistoryIndex === null) {
          inputHistorySignatureRef.current = inputHistorySignature;
          setHistoryDraft(input);
        }
        setHistoryIndex(nextIndex);
        applyHistoryInput(inputHistory[nextIndex] ?? "");
        return;
      }
    }

    if (event.key === "ArrowDown" && activeHistoryIndex !== null) {
      event.preventDefault();
      const nextIndex = activeHistoryIndex + 1;
      if (nextIndex < inputHistory.length) {
        setHistoryIndex(nextIndex);
        applyHistoryInput(inputHistory[nextIndex] ?? "");
      } else {
        applyHistoryInput(historyDraft ?? "", true);
      }
    }
  };

  return { resetHistoryBrowsing, handleHistoryKey };
}
