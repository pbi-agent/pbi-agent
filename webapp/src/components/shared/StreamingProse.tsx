import { createContext, useContext, useState, type CSSProperties, type ReactNode } from "react";

// Only the trailing paragraph/list item needs animation state. Keep the entire
// text in layout and available to selection, without reparsing Markdown per frame.
export const StreamingEnd = createContext<number | undefined>(undefined);

export function StreamingProse({ end, children }: { end?: number; children: ReactNode }) {
  const activeEnd = useContext(StreamingEnd);
  const active = Boolean(end) && end === activeEnd;
  const [streamed, setStreamed] = useState(active);
  if (active && !streamed) setStreamed(true);
  // Keep streamed text mounted once it settles, so a selection in it survives.
  if (!active && !streamed) return children;
  if (typeof children === "string") return <ProseTail text={children} active={active} />;
  if (!Array.isArray(children)) return children;
  const nodes = children as ReactNode[];
  const tail = nodes.at(-1);
  if (typeof tail !== "string") return nodes;
  return [...nodes.slice(0, -1), <ProseTail key={nodes.length} text={tail} active={active} />];
}

type Reveal = { start: number; end: number; delay: number };

type ProseState = { text: string; reveals: Reveal[]; settled: boolean };

function append(previous: ProseState, text: string, settled: boolean): ProseState {
  const start = previous.text.length;
  // Replacements and large catch-up snapshots should never replay history.
  if (!text.startsWith(previous.text) || (!settled && text.length - start > 160)) {
    return { text, reveals: [], settled };
  }
  if (settled) {
    const extended = previous.reveals.length > 0 && text.length > start;
    return {
      text,
      reveals: extended ? [...previous.reveals, { start, end: text.length, delay: 0 }] : previous.reveals,
      settled,
    };
  }
  const pieces = text.slice(start).match(/\s*\S+|\s+$/gu) ?? [];
  let offset = start;
  const added = pieces.map((piece, index) => {
    const from = offset;
    offset += piece.length;
    return { start: from, end: offset, delay: index * Math.min(20, 80 / pieces.length) };
  });
  // Retire old spans into one plain text node. Stable offsets keep in-flight
  // fades running across subsequent snapshots instead of restarting them.
  return { text, reveals: [...previous.reveals, ...added].slice(-24), settled };
}

function ProseTail({ text, active }: { text: string; active: boolean }) {
  const [state, setState] = useState(() => append({ text: "", reveals: [], settled: false }, text, !active));
  // Settling is final: reviving the class would replay finished fades.
  const settled = state.settled || !active;
  if (state.text !== text || state.settled !== settled) setState(append(state, text, settled));
  return <>
    {text.slice(0, state.reveals[0]?.start)}
    {state.reveals.map(({ start, end, delay }) => (
      <span key={start} className={settled ? undefined : "stream-prose"} style={{ "--reveal-delay": `${delay}ms` } as CSSProperties}>
        {text.slice(start, end)}
      </span>
    ))}
  </>;
}
