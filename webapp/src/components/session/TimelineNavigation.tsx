import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import { useMessageScroller } from "@shadcn/react/message-scroller";
import { ArrowDownIcon, ChevronRightIcon } from "lucide-react";
import { createContext, memo, useCallback, useContext, useEffect, useMemo, useState, type RefObject } from "react";
import { createPortal } from "react-dom";
import { parsePasteMessage } from "../../lib/pasteSnippets";
import { parseReplyMessage } from "../../lib/replySnippets";
import type { TimelineMessageItem } from "../../types";
import { Button } from "../ui/button";
import { Tick, TickRail } from "../ui/tick-rail";
import { formatCostUsd, formatWorkingDuration } from "./WorkingSummary";
import { ActivityFollow } from "./activityFollow";
import { summarizeTurn, type TimelineTurn } from "./timelineTurns";

/** Where the page title leaves room for the prompt of the turn being read. */
export const PromptSlot = createContext<HTMLElement | null>(null);

/** What the menu of the session can do with the transcript. */
export type TranscriptControl = {
  turns: readonly TimelineTurn[];
  jump: (turnKey: string) => void;
  /** Opens the search field. `onClose` takes the focus from there. */
  find: (onClose: () => void) => void;
};

export function useJumpToTurn() {
  const { scrollToMessage } = useMessageScroller();
  return useCallback((key: string) => {
    scrollToMessage(key, { align: "start", behavior: "smooth" });
  }, [scrollToMessage]);
}

type PromptedTurn = TimelineTurn & { prompt: TimelineMessageItem };

export function promptPreview({ content, fileAttachments, imageAttachments }: TimelineMessageItem): string {
  const { text, snippets } = parseReplyMessage(parsePasteMessage(content).text);
  const line = text.trim().replace(/\s+/g, " ").slice(0, 160);
  return line || snippets[0]?.comment || imageAttachments?.[0]?.name || fileAttachments?.[0]?.name || msg("session.attachment");
}

type TurnInView = {
  /** Turn being read. */
  current: string | null;
  /** Turn at the top of the viewport when its own prompt scrolled out of sight. */
  hiddenPrompt: string | null;
};

function findTurnInView(viewport: HTMLElement): TurnInView {
  const { top } = viewport.getBoundingClientRect();
  const atEnd = viewport.scrollHeight - viewport.scrollTop - viewport.clientHeight <= 2;
  // Turns below the first third are still ahead of the reader, unless there is nothing left to scroll.
  const line = top + viewport.clientHeight * (atEnd ? 1 : 1 / 3);
  const view: TurnInView = { current: null, hiddenPrompt: null };
  for (const prompt of viewport.querySelectorAll<HTMLElement>('[data-turn] > [data-timeline-entry="user"]')) {
    const box = prompt.getBoundingClientRect();
    if (box.top > line) break;
    const key = prompt.parentElement?.dataset.turn ?? null;
    view.current = key;
    if (box.top <= top + 8) view.hiddenPrompt = box.bottom < top + 8 ? key : null;
  }
  return view;
}

function useTurnInView(viewportRef: RefObject<HTMLElement | null>, turnCount: number): TurnInView {
  const [view, setView] = useState<TurnInView>({ current: null, hiddenPrompt: null });
  useEffect(() => {
    const viewport = viewportRef.current;
    if (!viewport) return;
    let frame = 0;
    function measure() {
      frame = 0;
      if (!viewport) return;
      const next = findTurnInView(viewport);
      setView((last) => last.current === next.current && last.hiddenPrompt === next.hiddenPrompt ? last : next);
    }
    function schedule() {
      if (!frame) frame = requestAnimationFrame(measure);
    }
    schedule();
    viewport.addEventListener("scroll", schedule, { passive: true });
    // Folding a turn moves the others without a scroll event.
    const observer = new ResizeObserver(schedule);
    if (viewport.firstElementChild) observer.observe(viewport.firstElementChild);
    return () => {
      cancelAnimationFrame(frame);
      viewport.removeEventListener("scroll", schedule);
      observer.disconnect();
    };
  }, [viewportRef, turnCount]);
  return view;
}

const TurnTick = memo(function TurnTick({ turn, current, onJump }: {
  turn: PromptedTurn;
  current: boolean;
  onJump: (key: string) => void;
}) {
  const { t: msg } = useTranslation("ui");
  const preview = promptPreview(turn.prompt);
  const { durationSeconds, costUsd } = useMemo(() => summarizeTurn(turn, true), [turn]);
  const took = [formatWorkingDuration(durationSeconds), formatCostUsd(costUsd)].filter(Boolean).join(" · ");
  return (
    <Tick
      current={current}
      aria-label={msg("session.goToPrompt", { value0: preview })}
      onClick={() => onJump(turn.key)}
      hint={<>
        <span className="line-clamp-3 text-left wrap-anywhere">{preview}</span>
        {took ? <span className="shrink-0 text-muted-foreground tabular-nums">{took}</span> : null}
      </>}
    />
  );
});

/** One tick per prompt along the right edge, and the prompt being read next to the page title. */
export function TurnNavigation({ turns, viewportRef }: {
  turns: readonly TimelineTurn[];
  viewportRef: RefObject<HTMLElement | null>;
}) {
  const { t: msg } = useTranslation("ui");
  const slot = useContext(PromptSlot);
  const jump = useJumpToTurn();
  const prompted = useMemo(() => turns.filter((turn): turn is PromptedTurn => turn.prompt !== null), [turns]);
  const view = useTurnInView(viewportRef, prompted.length);
  const above = prompted.find((turn) => turn.key === view.hiddenPrompt);
  return (
    <>
      {slot && above ? createPortal(
        <button
          type="button"
          key={above.key}
          className="flex min-w-0 animate-in cursor-pointer items-center gap-2 rounded-sm text-left text-muted-foreground outline-none fade-in slide-in-from-bottom-1 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring"
          aria-label={msg("session.backToPrompt", { value0: promptPreview(above.prompt) })}
          onClick={() => jump(above.key)}
        >
          <ChevronRightIcon aria-hidden="true" className="size-3.5 shrink-0" />
          <span className="truncate">{promptPreview(above.prompt)}</span>
        </button>,
        slot,
      ) : null}
      {prompted.length > 1 ? (
        <TickRail aria-label={msg("session.promptsInThisSession")} className="inset-y-8 right-3 z-10 hidden @2xl/chat:flex">
          {prompted.map((turn) => (
            <TurnTick key={turn.key} turn={turn} current={turn.key === view.current} onJump={jump} />
          ))}
        </TickRail>
      ) : null}
    </>
  );
}

/** Way back to the live edge. It only speaks up when something happened there. */
export function LatestButton({ changeKey, sent, active, away }: {
  changeKey: string;
  sent: boolean;
  active: boolean;
  away: boolean;
}) {
  const { t: msg } = useTranslation("ui");
  const { paused, resume } = useContext(ActivityFollow);
  const { scrollToEnd } = useMessageScroller();
  // Scrolling into history alone isn't an unread event. Remember what was
  // visible at the live edge, ignoring hidden retries and timer ticks.
  const [seen, setSeen] = useState(changeKey);
  if ((!away || sent) && seen !== changeKey) setSeen(changeKey);
  if (!away) return null;
  const news = paused && active ? msg("session.latestActivity") : !sent && seen !== changeKey ? msg("session.newMessagesBelow") : null;
  return (
    <div className="pointer-events-none absolute inset-x-0 bottom-3 z-10 flex animate-in justify-center fade-in slide-in-from-bottom-2 *:pointer-events-auto">
      <Button
        type="button"
        variant="secondary"
        size={news ? "pill" : "icon-sm"}
        aria-label={news ?? msg("session.jumpToLatest")}
        // Keep the reader's selection, and focus in the composer.
        onMouseDown={(event) => event.preventDefault()}
        onClick={() => paused ? resume() : scrollToEnd({ behavior: "smooth" })}
      >
        <ArrowDownIcon aria-hidden="true" />{news}
      </Button>
    </div>
  );
}
