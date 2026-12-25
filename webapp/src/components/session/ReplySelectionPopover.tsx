import { useImperativeHandle, type Ref, useCallback, useEffect, useLayoutEffect, useRef, useState, type JSX, type KeyboardEvent, type RefObject, type CSSProperties } from "react";
import { createPortal } from "react-dom";
import { CornerDownLeftIcon, MessageSquareQuoteIcon } from "lucide-react";
import { Button } from "../ui/button";
import { InputGroupTextarea } from "../ui/input-group";
import { Separator } from "../ui/separator";
import { cn } from "@/lib/utils";

const ASSISTANT_CONTENT_SELECTOR = "[data-timeline-entry=\"assistant\"] [data-timeline-content]";
const VIEWPORT_GUTTER = 8;
const ANCHOR_GAP = 9;
const NOTCH_INSET = 14;
const QUOTE_HIGHLIGHT = "reply-quote";
const QUICK_REPLIES = [
  { text: "Go ahead", hoverTone: "success" },
  { text: "No go", hoverTone: "danger" },
  { text: "Explain", hoverTone: "info" },
] as const;

type Anchor = { top: number; bottom: number; left: number };

type PopoverState = {
  mode: "shortcut" | "compose";
  quote: string;
  anchor: Anchor;
  /** The selected text; absent when replying to a whole turn. */
  range?: Range;
};

function closestElement(node: Node | null): Element | null {
  if (!node) return null;
  return node instanceof Element ? node : node.parentElement;
}

function assistantSelection(container: HTMLElement | null): Omit<PopoverState, "mode"> | null {
  const selection = window.getSelection();
  if (!selection || selection.isCollapsed || selection.rangeCount === 0) return null;
  const quote = selection.toString().trim();
  if (!quote) return null;
  const startContent = closestElement(selection.anchorNode)?.closest(ASSISTANT_CONTENT_SELECTOR);
  const endContent = closestElement(selection.focusNode)?.closest(ASSISTANT_CONTENT_SELECTOR);
  if (!startContent || startContent !== endContent) return null;
  if (container && !container.contains(startContent)) return null;
  const range = selection.getRangeAt(0);
  const rect = range.getBoundingClientRect();
  return {
    quote,
    range: range.cloneRange(),
    anchor: { top: rect.top, bottom: rect.bottom, left: rect.left + rect.width / 2 },
  };
}

function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(value, Math.max(min, max)));
}

/** Keep a gutter from every viewport edge, and the notch on the quoted text. */
function placePopover(anchor: Anchor, { width, height }: { width: number; height: number }) {
  const left = clamp(anchor.left - width / 2, VIEWPORT_GUTTER, window.innerWidth - width - VIEWPORT_GUTTER);
  const above = anchor.top - height - ANCHOR_GAP;
  const side = above >= VIEWPORT_GUTTER ? "top" as const : "bottom" as const;
  const top = clamp(
    side === "top" ? above : anchor.bottom + ANCHOR_GAP,
    VIEWPORT_GUTTER,
    window.innerHeight - height - VIEWPORT_GUTTER,
  );
  return { side, top, left, notch: clamp(anchor.left - left, NOTCH_INSET, width - NOTCH_INSET) };
}

/** Typing moves the browser selection into the field, so paint the quoted text ourselves. */
function useQuoteHighlight(range: Range | undefined): void {
  useEffect(() => {
    if (!range || typeof Highlight === "undefined") return;
    CSS.highlights.set(QUOTE_HIGHLIGHT, new Highlight(range));
    return () => {
      CSS.highlights.delete(QUOTE_HIGHLIGHT);
    };
  }, [range]);
}

function SelectionActions({ onCompose, onReply }: { onCompose: () => void; onReply: (text: string) => void }): JSX.Element {
  return (
    // Keep the text selected while a button is pressed.
    <div
      role="group"
      aria-label="Reply to selection"
      className="flex items-center p-0.5 text-muted-foreground"
      onMouseDown={(event) => event.preventDefault()}
    >
      <span className="flex text-foreground">
        <Button type="button" size="xs" variant="ghost" onClick={onCompose}>
          <MessageSquareQuoteIcon data-icon="inline-start" aria-hidden="true" className="text-primary" />
          Reply
        </Button>
      </span>
      <Separator orientation="vertical" className="mx-0.5 my-1" />
      {QUICK_REPLIES.map(({ text, hoverTone }) => (
        <Button key={text} type="button" size="xs" variant="ghost" hoverTone={hoverTone} onClick={() => onReply(text)}>
          {text}
        </Button>
      ))}
    </div>
  );
}

function ReplyComposer({ quote, comment, onChange, onSubmit, onCancel }: {
  quote: string;
  comment: string;
  onChange: (comment: string) => void;
  onSubmit: () => void;
  onCancel: () => void;
}): JSX.Element {
  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Escape") {
      event.preventDefault();
      onCancel();
      return;
    }
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      onSubmit();
    }
  };
  return (
    <div className="flex flex-col">
      <blockquote className="mx-2.5 mt-2.5 mb-0 line-clamp-2 border-l-2 border-primary/60 pl-2 text-xs wrap-anywhere text-muted-foreground">{quote}</blockquote>
      <InputGroupTextarea
        autoFocus
        value={comment}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={handleKeyDown}
        placeholder="Add your comment…"
        aria-label="Reply comment"
        className="max-h-40 min-h-9"
        rows={1}
      />
      <div className="flex items-center justify-end gap-1 px-1.5 pb-1.5 text-muted-foreground">
        <Button type="button" size="xs" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="button" size="xs" onClick={onSubmit} disabled={!comment.trim()}>
          Add to message
          <CornerDownLeftIcon data-icon="inline-end" aria-hidden="true" />
        </Button>
      </div>
    </div>
  );
}

export type ReplyPopoverHandle = { open: (quote: string, trigger: HTMLElement) => void };

export function ReplySelectionPopover({
  ref,
  containerRef,
  onAddReply,
}: {
  ref?: Ref<ReplyPopoverHandle>;
  containerRef?: RefObject<HTMLElement | null>;
  onAddReply: (quote: string, comment: string) => void;
}): JSX.Element | null {
  const [state, setState] = useState<PopoverState | null>(null);
  const [comment, setComment] = useState("");
  const [size, setSize] = useState({ width: 0, height: 0 });
  const popoverRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLElement | null>(null);
  useImperativeHandle(ref, () => ({
    open(quote, trigger) {
      const rect = trigger.getBoundingClientRect();
      triggerRef.current = trigger;
      setComment("");
      setState({ mode: "compose", quote, anchor: { top: rect.top, bottom: rect.bottom, left: rect.left + rect.width / 2 } });
    },
  }));
  const stateRef = useRef<PopoverState | null>(null);
  useEffect(() => {
    stateRef.current = state;
  }, [state]);

  const close = useCallback(() => {
    triggerRef.current = null;
    setState(null);
    setComment("");
  }, []);

  useEffect(() => {
    const handlePointerUp = (event: MouseEvent) => {
      if (popoverRef.current?.contains(event.target as Node)) return;
      if (stateRef.current?.mode === "compose") return;
      // Wait for the browser to finalize the selection.
      window.setTimeout(() => {
        if (stateRef.current?.mode === "compose" || triggerRef.current) return;
        const next = assistantSelection(containerRef?.current ?? null);
        setState(next ? { mode: "shortcut", ...next } : null);
      }, 0);
    };
    const handlePointerDown = (event: MouseEvent) => {
      if (popoverRef.current?.contains(event.target as Node)) return;
      if (stateRef.current) close();
    };
    const handleSelectionChange = () => {
      if (stateRef.current?.mode !== "shortcut") return;
      if (!assistantSelection(containerRef?.current ?? null)) setState(null);
    };
    const handleScroll = () => {
      if (stateRef.current?.mode === "shortcut") setState(null);
    };
    document.addEventListener("mouseup", handlePointerUp);
    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("selectionchange", handleSelectionChange);
    window.addEventListener("scroll", handleScroll, true);
    return () => {
      document.removeEventListener("mouseup", handlePointerUp);
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("selectionchange", handleSelectionChange);
      window.removeEventListener("scroll", handleScroll, true);
    };
  }, [close, containerRef]);

  useQuoteHighlight(state?.mode === "compose" ? state.range : undefined);

  // Measure before paint; offset sizes ignore the opening zoom.
  useLayoutEffect(() => {
    const element = popoverRef.current;
    if (!element) return;
    const { offsetWidth: width, offsetHeight: height } = element;
    setSize((current) => current.width === width && current.height === height ? current : { width, height });
  }, [state, comment]);

  if (!state) return null;

  const addReply = (text: string) => {
    const trimmed = text.trim();
    if (!trimmed) return;
    onAddReply(state.quote, trimmed);
    window.getSelection()?.removeAllRanges();
    close();
  };
  const cancel = () => {
    triggerRef.current?.focus();
    close();
  };

  const composing = state.mode === "compose";
  const { side, top, left, notch } = placePopover(state.anchor, size);

  return createPortal(
    <div
      key={state.mode}
      ref={popoverRef}
      className={cn(
        "fixed top-(--reply-top) left-(--reply-left) z-50 max-w-(--reply-max-width) origin-(--reply-origin) rounded-lg border border-border bg-popover text-popover-foreground shadow-lg",
        // The duration is for the opening zoom only; moving must be instant.
        "transition-none motion-safe:animate-in motion-safe:fade-in-0 motion-safe:zoom-in-95 motion-safe:duration-150",
        composing && "w-88 focus-within:border-ring",
      )}
      data-reply-selection={state.mode}
      data-side={side}
      style={{
        "--reply-max-width": `${window.innerWidth - 2 * VIEWPORT_GUTTER}px`,
        "--reply-top": `${top}px`,
        "--reply-left": `${left}px`,
        "--reply-notch": `${notch}px`,
        "--reply-origin": `${notch}px ${side === "top" ? "100%" : "0%"}`,
      } as CSSProperties}
      role={composing ? "dialog" : undefined}
      aria-label={composing ? "Reply to selection" : undefined}
    >
      <span
        aria-hidden="true"
        className={cn(
          "absolute left-(--reply-notch) size-2 -translate-x-1/2 rotate-45 border-inherit bg-popover",
          side === "top" ? "-bottom-1.25 border-r border-b" : "-top-1.25 border-t border-l",
        )}
      />
      {composing ? (
        <ReplyComposer
          quote={state.quote}
          comment={comment}
          onChange={setComment}
          onSubmit={() => addReply(comment)}
          onCancel={cancel}
        />
      ) : (
        <SelectionActions onCompose={() => setState({ ...state, mode: "compose" })} onReply={addReply} />
      )}
    </div>,
    document.body,
  );
}
