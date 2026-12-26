/** Compares lines word by word: which ones belong together, and what changed inside them. */

/** Changed characters of one line, as [start, end) offsets. */
export type Mark = readonly [start: number, end: number];

const WORDS = /[\p{L}\p{N}_]+|\s+|[^\p{L}\p{N}_\s]/gu;
// Beyond these sizes a comparison costs more than it tells.
const MAX_WORD_GRID = 10_000;
const MAX_LINE_GRID = 2_500;
const SIMILAR = 0.5;
/** Above this share a line reads as replaced, and marking most of it says nothing. */
const REWRITTEN = 0.6;
/** Except in short lines, where little is always a large share. */
const SHORT_LINE = 16;

function words(text: string): string[] {
  return text.match(WORDS) ?? [];
}

/** Longest common subsequence of two lists, as index pairs in order. */
function commonPairs(rows: number, columns: number, score: (row: number, column: number) => number): [number, number][] {
  const width = columns + 1;
  const best = new Float64Array((rows + 1) * width);
  for (let row = rows - 1; row >= 0; row -= 1) {
    for (let column = columns - 1; column >= 0; column -= 1) {
      const gain = score(row, column);
      const skip = Math.max(best[(row + 1) * width + column], best[row * width + column + 1]);
      best[row * width + column] = gain > 0 ? Math.max(skip, gain + best[(row + 1) * width + column + 1]) : skip;
    }
  }
  const pairs: [number, number][] = [];
  let row = 0;
  let column = 0;
  while (row < rows && column < columns) {
    const here = best[row * width + column];
    if (here === best[(row + 1) * width + column]) row += 1;
    else if (here === best[row * width + column + 1]) column += 1;
    else pairs.push([row++, column++]);
  }
  return pairs;
}

/** Share of words two lines have in common, from 0 to 1. */
function similarity(left: string[], right: string[]): number {
  const counts = new Map<string, number>();
  for (const word of left) counts.set(word, (counts.get(word) ?? 0) + 1);
  let common = 0;
  for (const word of right) {
    const count = counts.get(word) ?? 0;
    if (count > 0) {
      common += 1;
      counts.set(word, count - 1);
    }
  }
  return left.length + right.length ? (2 * common) / (left.length + right.length) : 0;
}

/**
 * Removed and added lines that are versions of the same line. A block that keeps
 * its number of lines was edited in place, so its lines pair up by position.
 */
export function pairLines(removed: readonly string[], added: readonly string[]): [number, number][] {
  if (removed.length === added.length) return removed.map((_, index) => [index, index]);
  if (!removed.length || !added.length || removed.length * added.length > MAX_LINE_GRID) return [];
  const solid = (line: string) => words(line).filter((word) => word.trim());
  const left = removed.map(solid);
  const right = added.map(solid);
  return commonPairs(removed.length, added.length, (row, column) => {
    const share = similarity(left[row], right[column]);
    return share >= SIMILAR ? share : 0;
  });
}

function toMarks(parts: readonly string[], kept: ReadonlySet<number>): Mark[] {
  const marks: [number, number][] = [];
  let offset = 0;
  for (const [index, part] of parts.entries()) {
    const end = offset + part.length;
    const last = marks.at(-1);
    // A new indentation shows by itself.
    const indent = index === 0 && !part.trim();
    if (!kept.has(index) && !indent) {
      if (last?.[1] === offset) last[1] = end;
      else marks.push([offset, end]);
    } else if (last?.[1] === offset && !part.trim() && index + 1 < parts.length && !kept.has(index + 1)) {
      // Two changed words next to each other read as one change.
      last[1] = end;
    }
    offset = end;
  }
  return marks;
}

function markedShare(text: string, marks: readonly Mark[]): number {
  const solid = (value: string) => value.replace(/\s/g, "").length;
  const total = solid(text);
  return total ? marks.reduce((sum, [start, end]) => sum + solid(text.slice(start, end)), 0) / total : 1;
}

/** The words that differ between two versions of a line, or null when most of it does. */
export function changedWords(before: string, after: string): { before: Mark[]; after: Mark[] } | null {
  if (before === after) return null;
  const left = words(before);
  const right = words(after);
  const shortest = Math.min(left.length, right.length);
  let head = 0;
  while (head < shortest && left[head] === right[head]) head += 1;
  let tail = 0;
  while (tail < shortest - head && left[left.length - 1 - tail] === right[right.length - 1 - tail]) tail += 1;

  const rows = left.length - head - tail;
  const columns = right.length - head - tail;
  const keptLeft = new Set<number>();
  const keptRight = new Set<number>();
  for (let index = 0; index < head; index += 1) {
    keptLeft.add(index);
    keptRight.add(index);
  }
  for (let index = 1; index <= tail; index += 1) {
    keptLeft.add(left.length - index);
    keptRight.add(right.length - index);
  }
  if (rows * columns <= MAX_WORD_GRID) {
    const middle = commonPairs(rows, columns, (row, column) => (left[head + row] === right[head + column] ? 1 : 0));
    for (const [row, column] of middle) {
      keptLeft.add(head + row);
      keptRight.add(head + column);
    }
  }
  const marks = { before: toMarks(left, keptLeft), after: toMarks(right, keptRight) };
  const share = Math.max(markedShare(before, marks.before), markedShare(after, marks.after));
  const short = Math.min(before.trim().length, after.trim().length) <= SHORT_LINE;
  const both = Math.min(markedShare(before, marks.before), markedShare(after, marks.after));
  return (short ? both : share) > REWRITTEN ? null : marks;
}
