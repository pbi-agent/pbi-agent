import { ChevronDownIcon, ChevronUpIcon, SearchIcon, XIcon } from "lucide-react";
import { useContext, useEffect, useRef, useState, type KeyboardEvent, type RefObject } from "react";
import { useTranslation } from "react-i18next";
import { InputGroup, InputGroupAddon, InputGroupButton, InputGroupInput } from "../ui/input-group";
import { ActivityFollow } from "./activityFollow";
import { findInTranscript, revealMatch } from "./transcriptSearch";

const RESCAN_DELAY_MS = 150;

function useMatches(viewportRef: RefObject<HTMLElement | null>) {
  const { pause } = useContext(ActivityFollow);
  const [query, setQuery] = useState("");
  const [matches, setMatches] = useState<Range[]>([]);
  const [selected, setSelected] = useState(0);
  // Messages can go away while the field is open.
  const index = Math.min(selected, Math.max(0, matches.length - 1));

  function select(next: number, among = matches) {
    setSelected(next);
    const viewport = viewportRef.current;
    if (!viewport || !among[next]) return;
    pause();
    revealMatch(among[next], viewport);
  }

  function search(next: string) {
    setQuery(next);
    const viewport = viewportRef.current;
    if (!viewport) return;
    const found = findInTranscript(viewport, next);
    setMatches(found);
    if (!found.length) return;
    // Stay with the match while the word is typed, or start from what is being read.
    const current = matches[index];
    const { top } = viewport.getBoundingClientRect();
    select(Math.max(0, found.findIndex((range) => current
      ? range.compareBoundaryPoints(Range.START_TO_START, current) >= 0
      : range.getBoundingClientRect().bottom > top)), found);
  }

  // Answers keep growing, and steps unfold, while the field is open.
  useEffect(() => {
    const viewport = viewportRef.current;
    if (!viewport || !query) return;
    let timer: number | undefined;
    const observer = new MutationObserver(() => {
      timer ??= window.setTimeout(() => {
        timer = undefined;
        setMatches(findInTranscript(viewport, query));
      }, RESCAN_DELAY_MS);
    });
    observer.observe(viewport, { childList: true, characterData: true, subtree: true });
    return () => {
      observer.disconnect();
      window.clearTimeout(timer);
    };
  }, [viewportRef, query]);

  useEffect(() => {
    if (typeof Highlight === "undefined" || !matches.length) return;
    const current = new Highlight(matches[index]);
    current.priority = 1;
    // One by one: tens of thousands of matches are too many arguments for one call.
    const all = new Highlight();
    for (const match of matches) all.add(match);
    CSS.highlights.set("find-matches", all);
    CSS.highlights.set("find-current", current);
    return () => {
      CSS.highlights.delete("find-matches");
      CSS.highlights.delete("find-current");
    };
  }, [matches, index]);

  return {
    query, search, index, count: matches.length,
    step: (by: number) => {
      if (matches.length) select((index + by + matches.length) % matches.length);
    },
  };
}

/** Looks for text in the messages on screen. `request` changes each time the reader asks for it. */
export function TranscriptFind({ viewportRef, request, onClose }: {
  viewportRef: RefObject<HTMLElement | null>;
  request: unknown;
  onClose: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  const inputRef = useRef<HTMLInputElement>(null);
  const { query, search, index, count, step } = useMatches(viewportRef);
  useEffect(() => {
    inputRef.current?.focus();
    inputRef.current?.select();
  }, [request]);

  function handleKeyDown(event: KeyboardEvent) {
    if (event.nativeEvent.isComposing) return;
    if (event.key === "Escape") onClose();
    else if (event.key === "Enter" && event.target === inputRef.current) step(event.shiftKey ? -1 : 1);
    else return;
    event.preventDefault();
    event.stopPropagation();
  }

  return (
    <search
      data-transcript-find=""
      className="absolute top-1 right-2 left-2 z-20 ml-auto max-w-80 rounded-lg bg-popover shadow-md"
      onKeyDown={handleKeyDown}
    >
      <InputGroup>
        <InputGroupAddon><SearchIcon aria-hidden="true" /></InputGroupAddon>
        <InputGroupInput
          ref={inputRef}
          value={query}
          placeholder={msg("session.findInChat")}
          aria-label={msg("session.findInChat")}
          onChange={(event) => search(event.target.value)}
        />
        <InputGroupAddon align="inline-end">
          <span role="status" className="text-xs whitespace-nowrap tabular-nums">
            {!query.trim() ? null : count
              ? msg("session.matchPosition", { value0: index + 1, value1: count })
              : msg("session.noMatches")}
          </span>
          <InputGroupButton size="icon-xs" disabled={!count} aria-label={msg("session.previousMatch")} onClick={() => step(-1)}>
            <ChevronUpIcon />
          </InputGroupButton>
          <InputGroupButton size="icon-xs" disabled={!count} aria-label={msg("session.nextMatch")} onClick={() => step(1)}>
            <ChevronDownIcon />
          </InputGroupButton>
          <InputGroupButton size="icon-xs" aria-label={msg("common.close")} onClick={onClose}>
            <XIcon />
          </InputGroupButton>
        </InputGroupAddon>
      </InputGroup>
    </search>
  );
}
