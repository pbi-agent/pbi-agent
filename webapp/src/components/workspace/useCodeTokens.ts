import { useMemo } from "react";
import type { ThemedToken } from "shiki";
import { useLiveHighlight, type LiveCode } from "@/lib/liveHighlight";
import type { CodeLine, FileDiff } from "./diffModel";

type TokenRows = readonly (readonly ThemedToken[])[];
export type CodeTokens = { old: TokenRows; now: TokenRows };

const NO_ROWS: TokenRows = [];

function rowsOf(code: LiveCode | null): TokenRows {
  return code?.rows ?? NO_ROWS;
}

/** Every line ends with a line break, so the highlighter counts all of them as finished. */
function sourceOf(lines: readonly string[]): string {
  return lines.length ? `${lines.join("\n")}\n` : "";
}

/**
 * Syntax colors of both versions of a file. Each version is highlighted as a
 * whole, so strings and comments that start far above a change stay correct.
 * Long files fill in over several short tasks.
 */
export function useCodeTokens(diff: FileDiff, language: string | undefined): CodeTokens {
  const nowSource = useMemo(() => sourceOf(diff.newLines), [diff]);
  const oldSource = useMemo(() => (diff.removed ? sourceOf(diff.oldLines) : ""), [diff]);
  const now = rowsOf(useLiveHighlight(nowSource, language));
  const old = rowsOf(useLiveHighlight(oldSource, language));
  return useMemo(() => ({ old, now }), [old, now]);
}

export function tokensOf(tokens: CodeTokens, line: CodeLine | null | undefined) {
  return line ? tokens[line.kind === "removed" ? "old" : "now"][line.index] : undefined;
}
