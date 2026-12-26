import { useCallback, useContext, useEffect, useRef, type RefObject } from "react";
import { SessionActionsContext } from "../session/sessionActions";
import { linesBetween, linesIn, quoteLines, QUOTE_ATTRIBUTE } from "./quoteLines";

type Lines = ReturnType<typeof linesIn>;

const PICKED = "data-picked";

function lineAt(x: number, y: number): Lines[number] | null {
  return document.elementFromPoint(x, y)?.closest<Lines[number]>("[data-line][data-n]") ?? null;
}

/**
 * Comments on lines of code: click a line number, or drag over several, and
 * write what should happen with them. The comment goes into the next message.
 */
export function useLineComments(scrollerRef: RefObject<HTMLElement | null>) {
  const reply = useContext(SessionActionsContext)?.reply;
  const picked = useRef<Lines>([]);

  const pick = useCallback((lines: Lines) => {
    for (const line of picked.current) if (!lines.includes(line)) line.removeAttribute(PICKED);
    for (const line of lines) line.setAttribute(PICKED, "");
    picked.current = lines;
  }, []);

  const write = useCallback((lines: Lines) => {
    const scroller = scrollerRef.current;
    const path = lines[0]?.closest(`[${QUOTE_ATTRIBUTE}]`)?.getAttribute(QUOTE_ATTRIBUTE);
    if (!reply || !scroller || !path) return;
    pick(lines);
    const last = lines[lines.length - 1];
    reply(quoteLines(path, lines), scroller, {
      anchor: last.querySelector<HTMLElement>("[data-gutter]") ?? last,
      onClose: () => pick([]),
    });
  }, [pick, reply, scrollerRef]);

  useEffect(() => {
    const scroller = scrollerRef.current;
    if (!scroller || !reply) return;
    let from: Lines[number] | null = null;
    function start(event: PointerEvent) {
      const gutter = (event.target as Element).closest?.("[data-gutter]");
      if (!gutter || event.button !== 0) return;
      // Dragging here picks lines instead of selecting text.
      event.preventDefault();
      from = gutter.closest<Lines[number]>("[data-line][data-n]");
      if (from) pick([from]);
      scroller?.setPointerCapture(event.pointerId);
    }
    function move(event: PointerEvent) {
      if (!from) return;
      const to = lineAt(event.clientX, event.clientY);
      if (to) pick(linesBetween(from, to));
    }
    function end() {
      if (!from) return;
      from = null;
      write(picked.current);
    }
    function cancel() {
      from = null;
      pick([]);
    }
    scroller.toggleAttribute("data-commentable", true);
    scroller.addEventListener("pointerdown", start);
    scroller.addEventListener("pointermove", move);
    scroller.addEventListener("pointerup", end);
    scroller.addEventListener("pointercancel", cancel);
    return () => {
      scroller.toggleAttribute("data-commentable", false);
      scroller.removeEventListener("pointerdown", start);
      scroller.removeEventListener("pointermove", move);
      scroller.removeEventListener("pointerup", end);
      scroller.removeEventListener("pointercancel", cancel);
    };
  }, [pick, reply, scrollerRef, write]);

  /** Writes a comment about everything in `element`, such as the change being read. */
  return useCallback((element: Element | null | undefined) => {
    if (element) write(linesIn(element));
  }, [write]);
}
