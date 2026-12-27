import { useTranslation } from "react-i18next";
import { locale } from "@/i18n/format";
import { createContext, memo, useContext, type CSSProperties, type ReactNode } from "react";
import type { ThemedToken } from "shiki";
import { useNearViewport } from "@/lib/nearViewport";
import type { CodeLine, SideRow } from "./diffModel";
import { tokensOf, type CodeTokens } from "./useCodeTokens";

const LINES_PER_CHUNK = 50;
const MAX_SHOWN_LINE = 4_000;
const TAB_COLUMNS = 4;
/** Wrapped text starts a little further in than its own line, up to this column. */
const MAX_HANG = 32;

/** Characters that fit on one line, to guess the height of lines that are not drawn yet. */
export const CodeColumns = createContext(0);

export type LineRange = { start: number; end: number };

type Token = Pick<ThemedToken, "content" | "htmlStyle">;
type Piece = { text: string; style: Token["htmlStyle"]; marked: boolean };

/** Cuts the colored parts of a line at the edges of its changed words. */
function linePieces({ text, marks = [] }: CodeLine, tokens: readonly Token[] | undefined): Piece[] {
  const pieces: Piece[] = [];
  let offset = 0;
  for (const { content, htmlStyle } of tokens ?? [{ content: text, htmlStyle: undefined }]) {
    const end = Math.min(offset + content.length, MAX_SHOWN_LINE);
    let at = offset;
    const cut = (to: number, marked: boolean) => {
      if (to > at) pieces.push({ text: text.slice(at, to), style: htmlStyle, marked });
      at = Math.max(at, to);
    };
    for (const [from, to] of marks) {
      if (to <= at || from >= end) continue;
      cut(from, false);
      cut(Math.min(to, end), true);
    }
    cut(end, false);
    offset += content.length;
    if (offset >= MAX_SHOWN_LINE) break;
  }
  return pieces;
}

function hangOf(text: string): number {
  let columns = 0;
  for (const char of text) {
    if (char === "\t") columns += TAB_COLUMNS;
    else if (char === " ") columns += 1;
    else break;
  }
  return Math.min(columns, MAX_HANG) + 2;
}

const Line = memo(function Line({ line, tokens, targeted }: {
  line: CodeLine;
  tokens: readonly Token[] | undefined;
  targeted: boolean;
}) {
  const { t: msg } = useTranslation("ui");
  const number = line.now ?? line.old ?? undefined;
  const more = line.text.length - MAX_SHOWN_LINE;
  return (
    <div
      data-line={line.kind}
      data-n={number}
      data-target={targeted ? "" : undefined}
      data-fresh={line.fresh ? "" : undefined}
      style={{ "--hang": hangOf(line.text) } as CSSProperties}
    >
      <span data-gutter={number} aria-hidden="true" />
      <code>
        {line.text ? linePieces(line, tokens).map(({ text, style, marked }, index) => (
          marked ? <mark key={index} style={style as CSSProperties}>{text}</mark>
            : style ? <span key={index} style={style as CSSProperties}>{text}</span> : text
        )) : "\n"}
        {more > 0 ? <span data-cut-line="">{` ${msg("workspace.moreCharacters", { value0: more.toLocaleString(locale()) })}`}</span> : null}
      </code>
    </div>
  );
});

function isTargeted(line: CodeLine, target: LineRange | null) {
  return target !== null && line.now !== null && line.now >= target.start && line.now <= target.end;
}

function chunksOf<T>(items: readonly T[]): T[][] {
  const chunks: T[][] = [];
  for (let start = 0; start < items.length; start += LINES_PER_CHUNK) {
    chunks.push(items.slice(start, start + LINES_PER_CHUNK));
  }
  return chunks;
}

/** Lines are drawn in chunks: first the ones close to view, the others when there is time. */
function Chunk({ height, now, children }: { height: number; now: boolean; children: () => ReactNode }) {
  const [ref, near] = useNearViewport({ eventually: true, now });
  return (
    <div ref={ref} data-slot="code-chunk" data-drawn={near ? "" : undefined} style={{ "--lines": height } as CSSProperties}>
      {near ? children() : null}
    </div>
  );
}

function wrappedHeight(text: string, columns: number): number {
  return columns > 0 ? Math.max(1, Math.ceil(Math.min(text.length, MAX_SHOWN_LINE) / columns)) : 1;
}

type LineChunkProps = { lines: CodeLine[]; tokens: CodeTokens; target: LineRange | null; now?: boolean };

const LineChunk = memo(function LineChunk({ lines, tokens, target, now = false }: LineChunkProps) {
  const columns = useContext(CodeColumns);
  return (
    <Chunk
      height={lines.reduce((sum, line) => sum + wrappedHeight(line.text, columns), 0)}
      now={now || target !== null}
    >
      {() => lines.map((line) => (
        <Line key={line.index} line={line} tokens={tokensOf(tokens, line)} targeted={isTargeted(line, target)} />
      ))}
    </Chunk>
  );
}, (before, after) => (
  before.lines === after.lines
  && before.target === after.target
  && before.now === after.now
  && [after.lines[0], after.lines.at(-1)].every((line) => tokensOf(before.tokens, line) === tokensOf(after.tokens, line))
));

/** Chunks that fill a screen, also when the last one holds only a few lines. */
const CHUNKS_PER_SCREEN = 2;

export type LinesProps = {
  tokens: CodeTokens;
  target: LineRange | null;
  /** The end that comes into view first, to be drawn right away. */
  edge?: "start" | "end" | null;
};

function isAtEdge(index: number, count: number, edge: LinesProps["edge"]) {
  return edge === "start" ? index < CHUNKS_PER_SCREEN : edge === "end" && index >= count - CHUNKS_PER_SCREEN;
}

/** Lines below each other, each with one number. */
export const CodeLines = memo(function CodeLines({ lines, tokens, target, edge = null }: LinesProps & { lines: CodeLine[] }) {
  const chunks = useChunks(lines);
  return chunks.map((chunk, index) => (
    <LineChunk
      key={index}
      lines={chunk}
      tokens={tokens}
      now={isAtEdge(index, chunks.length, edge)}
      target={target && chunk.some((line) => isTargeted(line, target)) ? target : null}
    />
  ));
});

const cache = new WeakMap<readonly unknown[], unknown[][]>();

/** The same lines always give the same chunks, so finished ones are not drawn again. */
function useChunks<T>(items: readonly T[]): T[][] {
  let chunks = cache.get(items) as T[][] | undefined;
  if (!chunks) {
    chunks = chunksOf(items);
    cache.set(items, chunks);
  }
  return chunks;
}

function Side({ line, tokens, target, side }: {
  line: CodeLine | null;
  tokens: CodeTokens;
  target: LineRange | null;
  side: "old" | "now";
}) {
  if (!line) return <div data-side={side} data-line="none" />;
  // An unchanged line has a number on each side.
  const shown = line.kind === "same" && side === "old" ? { ...line, now: null } : line;
  return (
    <div data-side={side}>
      <Line line={shown} tokens={tokensOf(tokens, line)} targeted={side === "now" && isTargeted(line, target)} />
    </div>
  );
}

type SideChunkProps = { rows: SideRow[]; tokens: CodeTokens; target: LineRange | null; now: boolean };

const SideChunk = memo(function SideChunk({ rows, tokens, target, now }: SideChunkProps) {
  const columns = Math.floor(useContext(CodeColumns) / 2);
  const height = rows.reduce((sum, { left, right }) => (
    sum + Math.max(wrappedHeight(left?.text ?? "", columns), wrappedHeight(right?.text ?? "", columns))
  ), 0);
  return (
    <Chunk height={height} now={now || target !== null}>
      {() => rows.map(({ left, right }, index) => (
        <div key={index} data-row="">
          <Side line={left} tokens={tokens} target={null} side="old" />
          <Side line={right} tokens={tokens} target={target} side="now" />
        </div>
      ))}
    </Chunk>
  );
}, (before, after) => (
  before.rows === after.rows
  && before.target === after.target
  && before.now === after.now
  && [after.rows[0], after.rows.at(-1)].every((row) => (
    tokensOf(before.tokens, row?.left) === tokensOf(after.tokens, row?.left)
    && tokensOf(before.tokens, row?.right) === tokensOf(after.tokens, row?.right)
  ))
));

/** Both versions next to each other. */
export const CodeSides = memo(function CodeSides({ rows, tokens, target, edge = null }: LinesProps & { rows: SideRow[] }) {
  const chunks = useChunks(rows);
  return chunks.map((chunk, index) => (
    <SideChunk
      key={index}
      rows={chunk}
      tokens={tokens}
      now={isAtEdge(index, chunks.length, edge)}
      target={target && chunk.some(({ right }) => right && isTargeted(right, target)) ? target : null}
    />
  ));
});
