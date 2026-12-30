import { useTranslation } from "react-i18next";
import { useImperativeHandle, type Ref, useCallback, useEffect, useLayoutEffect, useRef, useState, type JSX, type KeyboardEvent, type RefObject, type CSSProperties } from "react";
import { createPortal } from "react-dom";
import { CornerDownLeftIcon, MessageSquareQuoteIcon } from "lucide-react";
import { Button } from "../ui/button";
import { InputGroupTextarea } from "../ui/input-group";
import { Separator } from "../ui/separator";
import { formatLocation, parseCodeQuote } from "@/lib/codeQuote";
import { SCROLLER_ATTRIBUTE } from "@/lib/nearViewport";
import { cn } from "@/lib/utils";
import { quoteSelection } from "../workspace/quoteLines";
import type { ReplyOptions } from "./sessionActions";

const ASSISTANT_CONTENT_SELECTOR = "[data-timeline-entry=\"assistant\"] [data-timeline-content]";
const VIEWPORT_GUTTER = 8;
const ANCHOR_GAP = 9;
const NOTCH_INSET = 14;
const QUOTE_HIGHLIGHT = "reply-quote";
const EXPLAIN = { text: "Explain", labelKey: "shared.explain", hoverTone: "info" } as const;
const QUICK_REPLIES = [
  { text: "Go ahead", labelKey: "shared.yes", hoverTone: "success" },
  { text: "No go", labelKey: "shared.no", hoverTone: "danger" },
  EXPLAIN,
] as const;
/** Code has nothing to agree with. */
const CODE_REPLIES = [EXPLAIN];

type Anchor = {
  top: number;
  bottom: number;
  /** Where the notch points. */
  left: number;
  /** Goes below and to the right, to leave the lines above it in view. */
  below?: boolean;
};

type PopoverState = {
  mode: "shortcut" | "compose";
  quote: string;
  anchor: Anchor;
  /** The selected text; absent when replying to a whole turn. */
  range?: Range;
  /** The quote is from a file. Reading goes on there afterwards, not in the message box. */
  returnTo?: HTMLElement | null;
};

function closestElement(node: Node | null): Element | null {
  if (!node) return null;
  return node instanceof Element ? node : node.parentElement;
}

function answerQuote(selection: Selection, container: HTMLElement | null): string | null {
  const quote = selection.toString().trim();
  const startContent = closestElement(selection.anchorNode)?.closest(ASSISTANT_CONTENT_SELECTOR);
  const endContent = closestElement(selection.focusNode)?.closest(ASSISTANT_CONTENT_SELECTOR);
  if (!quote || !startContent || startContent !== endContent) return null;
  return container && !container.contains(startContent) ? null : quote;
}

/** Text selected in an answer, or in a file of the workspace panel. */
function quotableSelection(container: HTMLElement | null): Omit<PopoverState, "mode"> | null {
  const selection = window.getSelection();
  if (!selection || selection.isCollapsed || selection.rangeCount === 0) return null;
  const answer = answerQuote(selection, container);
  const quote = answer ?? quoteSelection(selection);
  if (!quote) return null;
  const range = selection.getRangeAt(0);
  const rect = range.getBoundingClientRect();
  return {
    quote,
    range: range.cloneRange(),
    anchor: { top: rect.top, bottom: rect.bottom, left: rect.left + rect.width / 2 },
    returnTo: answer ? undefined : closestElement(selection.anchorNode)?.closest<HTMLElement>(`[${SCROLLER_ATTRIBUTE}]`),
  };
}

function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(value, Math.max(min, max)));
}

/** Keep a gutter from every viewport edge, and the notch on the quoted text. */
function placePopover(anchor: Anchor, { width, height }: { width: number; height: number }) {
  const start = anchor.below ? anchor.left - NOTCH_INSET : anchor.left - width / 2;
  const left = clamp(start, VIEWPORT_GUTTER, window.innerWidth - width - VIEWPORT_GUTTER);
  const above = anchor.top - height - ANCHOR_GAP;
  const below = anchor.bottom + ANCHOR_GAP;
  const fitsBelow = anchor.below && below + height <= window.innerHeight - VIEWPORT_GUTTER;
  const side = above >= VIEWPORT_GUTTER && !fitsBelow ? "top" as const : "bottom" as const;
  const top = clamp(
    side === "top" ? above : below,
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

function SelectionActions({ code, onCompose, onReply }: {
  /** The text is from a file instead of an answer. */
  code: boolean;
  onCompose: () => void;
  onReply: (text: string) => void;
}): JSX.Element {
  const { t: msg } = useTranslation("ui");
  return (
    // Keep the text selected while a button is pressed.
    <div
      role="group"
      aria-label={msg("session.replyToSelection")}
      className="flex items-center p-0.5 text-muted-foreground"
      onMouseDown={(event) => event.preventDefault()}
    >
      <span className="flex text-foreground">
        <Button type="button" size="xs" variant="ghost" onClick={onCompose}>
          <MessageSquareQuoteIcon data-icon="inline-start" aria-hidden="true" className="text-primary" />
          {code ? msg("session.comment") : msg("session.reply")}
        </Button>
      </span>
      <Separator orientation="vertical" className="mx-0.5 my-1" />
      {(code ? CODE_REPLIES : QUICK_REPLIES).map(({ text, labelKey, hoverTone }) => (
        <Button key={text} type="button" size="xs" variant="ghost" hoverTone={hoverTone} onClick={() => onReply(text)}>
          {msg(labelKey)}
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
  const { t: msg } = useTranslation("ui");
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
  const code = parseCodeQuote(quote);
  return (
    <div className="flex flex-col">
      {code ? (
        <div className="mx-2.5 mt-2 flex min-w-0 text-xs text-muted-foreground" title={formatLocation(code)}>
          <span dir="rtl" className="min-w-0 truncate"><bdi dir="ltr">{formatLocation(code)}</bdi></span>
        </div>
      ) : (
        <blockquote className="mx-2.5 mt-2.5 mb-0 line-clamp-2 border-l-2 border-primary/60 pl-2 text-xs wrap-anywhere text-muted-foreground">{quote}</blockquote>
      )}
      <InputGroupTextarea
        autoFocus
        value={comment}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={handleKeyDown}
        placeholder={msg("session.addYourComment")}
        aria-label={msg("session.replyComment")}
        className="max-h-40 min-h-9"
        rows={1}
      />
      <div className="flex items-center justify-end gap-1 px-1.5 pb-1.5 text-muted-foreground">
        <Button type="button" size="xs" variant="ghost" onClick={onCancel}>
          {msg("common.cancel")}
        </Button>
        <Button type="button" size="xs" onClick={onSubmit} disabled={!comment.trim()}>
          {msg("session.addToMessage")}
          <CornerDownLeftIcon data-icon="inline-end" aria-hidden="true" />
        </Button>
      </div>
    </div>
  );
}

export type ReplyPopoverHandle = { open: (quote: string, trigger: HTMLElement, options?: ReplyOptions) => void };

export function ReplySelectionPopover({
  ref,
  containerRef,
  onAddReply,
}: {
  ref?: Ref<ReplyPopoverHandle>;
  containerRef?: RefObject<HTMLElement | null>;
  onAddReply: (quote: string, comment: string, range?: Range) => void;
}): JSX.Element | null {
  const { t: msg } = useTranslation("ui");
  const [state, setState] = useState<PopoverState | null>(null);
  const [comment, setComment] = useState("");
  const [size, setSize] = useState({ width: 0, height: 0 });
  const popoverRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLElement | null>(null);
  const onCloseRef = useRef<(() => void) | undefined>(undefined);
  useImperativeHandle(ref, () => ({
    open(quote, trigger, { anchor, onClose } = {}) {
      const { top, bottom, left, width } = (anchor ?? trigger).getBoundingClientRect();
      triggerRef.current = trigger;
      onCloseRef.current = onClose;
      setComment("");
      setState({
        mode: "compose",
        quote,
        anchor: { top, bottom, left: left + width / 2, below: anchor !== undefined },
        returnTo: anchor ? trigger : undefined,
      });
    },
  }));
  const stateRef = useRef<PopoverState | null>(null);
  useEffect(() => {
    stateRef.current = state;
  }, [state]);

  const close = useCallback(() => {
    triggerRef.current = null;
    onCloseRef.current?.();
    onCloseRef.current = undefined;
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
        const next = quotableSelection(containerRef?.current ?? null);
        setState(next ? { mode: "shortcut", ...next } : null);
      }, 0);
    };
    const handlePointerDown = (event: MouseEvent) => {
      if (popoverRef.current?.contains(event.target as Node)) return;
      if (stateRef.current) close();
    };
    const handleSelectionChange = () => {
      if (stateRef.current?.mode !== "shortcut") return;
      if (!quotableSelection(containerRef?.current ?? null)) setState(null);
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
    // Clearing the quote after focus can also clear the composer caret in Chrome.
    window.getSelection()?.removeAllRanges();
    if (state.range && state.returnTo === undefined) onAddReply(state.quote, trimmed, state.range);
    else onAddReply(state.quote, trimmed);
    // Fall back to the panel only if the composer did not take focus.
    if (popoverRef.current?.contains(document.activeElement)) state.returnTo?.focus({ preventScroll: true });
    close();
  };
  const cancel = () => {
    (triggerRef.current ?? state.returnTo)?.focus({ preventScroll: true });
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
      aria-label={composing ? msg("session.replyToSelection") : undefined}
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
        <SelectionActions
          code={state.returnTo !== undefined}
          onCompose={() => setState({ ...state, mode: "compose" })}
          onReply={addReply}
        />
      )}
    </div>,
    document.body,
  );
}
