import { changedWords, pairLines, type Mark } from "./lineMatch";

export type CodeLine = {
  kind: "same" | "added" | "removed";
  text: string;
  /** Line number in the old and the new file, null where the line does not exist. */
  old: number | null;
  now: number | null;
  /** Place among the lines of the old or new text, which can leave some out. */
  index: number;
  marks?: readonly Mark[];
  /** Added since the file was last read, while it was on screen. */
  fresh?: boolean;
};

export type SameBlock = { kind: "same"; key: string; lines: CodeLine[] };
export type ChangeBlock = {
  kind: "change";
  key: string;
  removed: CodeLine[];
  added: CodeLine[];
  /** Positions in `removed` and `added` of lines that are versions of each other. */
  pairs: [number, number][];
};
/** Unchanged lines that are not part of the diff. */
export type GapBlock = { kind: "gap"; key: string; count: number };
export type CodeBlock = SameBlock | ChangeBlock | GapBlock;

export type FileDiff = {
  blocks: CodeBlock[];
  added: number;
  removed: number;
  /** Lines of both versions, as far as the diff holds them. */
  oldLines: string[];
  newLines: string[];
};

export type ChangeTone = "added" | "removed" | "edited";

const HUNK = /^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@/;
/** Longer lines are not compared word by word. */
const MAX_MARKED_LINE = 600;

export function changeTone({ removed, added }: ChangeBlock): ChangeTone {
  if (!removed.length) return "added";
  return added.length ? "edited" : "removed";
}

function splitLines(text: string): string[] {
  const lines = text.split("\n").map((line) => (line.endsWith("\r") ? line.slice(0, -1) : line));
  if (lines.at(-1) === "") lines.pop();
  return lines;
}

/** A file without changes, as one block. */
export function plainFile(content: string): FileDiff {
  const newLines = splitLines(content);
  const lines = newLines.map((text, index): CodeLine => ({ kind: "same", text, old: index + 1, now: index + 1, index }));
  return {
    blocks: lines.length ? [{ kind: "same", key: "same-0", lines }] : [],
    added: 0,
    removed: 0,
    oldLines: newLines,
    newLines,
  };
}

function addMarks({ removed, added, pairs }: ChangeBlock) {
  for (const [left, right] of pairs) {
    const before = removed[left];
    const after = added[right];
    if (Math.max(before.text.length, after.text.length) > MAX_MARKED_LINE) continue;
    const marks = changedWords(before.text, after.text);
    if (!marks) continue;
    before.marks = marks.before;
    after.marks = marks.after;
  }
}

class DiffBuilder {
  readonly diff: FileDiff = { blocks: [], added: 0, removed: 0, oldLines: [], newLines: [] };
  private same: CodeLine[] = [];
  private removed: CodeLine[] = [];
  private added: CodeLine[] = [];

  private key(kind: CodeBlock["kind"]) {
    return `${kind}-${this.diff.blocks.length}`;
  }

  private endSame() {
    if (this.same.length) this.diff.blocks.push({ kind: "same", key: this.key("same"), lines: this.same });
    this.same = [];
  }

  private endChange() {
    if (this.removed.length || this.added.length) {
      const { removed, added } = this;
      const pairs = pairLines(removed.map((line) => line.text), added.map((line) => line.text));
      const block: ChangeBlock = { kind: "change", key: this.key("change"), removed, added, pairs };
      addMarks(block);
      this.diff.blocks.push(block);
    }
    this.removed = [];
    this.added = [];
  }

  flush() {
    this.endSame();
    this.endChange();
  }

  gap(count: number) {
    this.flush();
    if (count > 0) this.diff.blocks.push({ kind: "gap", key: this.key("gap"), count });
  }

  line(sign: string, text: string, old: number, now: number) {
    const { diff } = this;
    if (sign === "-") {
      this.endSame();
      // Removed lines after added ones start the next change.
      if (this.added.length) this.endChange();
      diff.removed += 1;
      this.removed.push({ kind: "removed", text, old, now: null, index: diff.oldLines.push(text) - 1 });
    } else if (sign === "+") {
      this.endSame();
      diff.added += 1;
      this.added.push({ kind: "added", text, old: null, now, index: diff.newLines.push(text) - 1 });
    } else {
      this.endChange();
      diff.oldLines.push(text);
      this.same.push({ kind: "same", text, old, now, index: diff.newLines.push(text) - 1 });
    }
  }
}

/** Reads the git diff of one file. Line counts tell where a hunk ends, so any text can be inside it. */
export function parseFileDiff(source: string): FileDiff {
  const builder = new DiffBuilder();
  let old = 1;
  let now = 1;
  let oldLeft = 0;
  let newLeft = 0;
  for (const raw of source.split("\n")) {
    if (oldLeft > 0 || newLeft > 0) {
      const sign = raw[0] ?? " ";
      if (sign === "\\") continue;
      const text = raw.endsWith("\r") ? raw.slice(1, -1) : raw.slice(1);
      builder.line(sign, text, old, now);
      if (sign !== "+") {
        old += 1;
        oldLeft -= 1;
      }
      if (sign !== "-") {
        now += 1;
        newLeft -= 1;
      }
      continue;
    }
    const hunk = HUNK.exec(raw);
    if (!hunk) continue;
    oldLeft = Number(hunk[2] ?? 1);
    newLeft = Number(hunk[4] ?? 1);
    // Git names the line before an empty side.
    const oldStart = Number(hunk[1]) + (oldLeft ? 0 : 1);
    const newStart = Number(hunk[3]) + (newLeft ? 0 : 1);
    builder.gap(newStart - now);
    old = oldStart;
    now = newStart;
  }
  builder.flush();
  return builder.diff;
}

function addedLines({ blocks }: FileDiff): CodeLine[] {
  return blocks.flatMap((block) => (block.kind === "change" ? block.added : []));
}

/** Points out what is new in a diff compared to an earlier one of the same file. */
export function markFresh(diff: FileDiff, earlier: FileDiff): void {
  const known = new Map<string, number>();
  for (const { text } of addedLines(earlier)) known.set(text, (known.get(text) ?? 0) + 1);
  for (const line of addedLines(diff)) {
    const count = known.get(line.text) ?? 0;
    if (count > 0) known.set(line.text, count - 1);
    else line.fresh = true;
  }
}

export type SideRow = { left: CodeLine | null; right: CodeLine | null };

/** Lines of a change next to each other, with versions of the same line on one row. */
export function sideRows({ removed, added, pairs }: ChangeBlock): SideRow[] {
  const rows: SideRow[] = [];
  let left = 0;
  let right = 0;
  for (const [pairedLeft, pairedRight] of [...pairs, [removed.length, added.length]]) {
    while (left < pairedLeft || right < pairedRight) {
      rows.push({
        left: left < pairedLeft ? removed[left++] : null,
        right: right < pairedRight ? added[right++] : null,
      });
    }
    if (left < removed.length && right < added.length) rows.push({ left: removed[left++], right: added[right++] });
  }
  return rows;
}

/** Unchanged lines kept in view around a change. */
const CONTEXT = 3;
/** Folding fewer lines would not save any space. */
const MIN_FOLD = 3;

/** Splits an unchanged block into what stays in view and what folds away. */
export function foldSame(lines: CodeLine[], { first, last }: { first: boolean; last: boolean }) {
  const head = first ? 0 : CONTEXT;
  const tail = last ? 0 : CONTEXT;
  if (lines.length - head - tail < MIN_FOLD) return { head: lines, hidden: [], tail: [] };
  return {
    head: lines.slice(0, head),
    hidden: lines.slice(head, lines.length - tail),
    tail: tail ? lines.slice(-tail) : [],
  };
}

const DECLARATION =
  /^(?:#{1,6}\s|@\w|(?:export|default|async|public|private|protected|static|abstract|final|pub|unsafe)\b|(?:def|class|function|func|fn|interface|struct|impl|trait|enum|type|namespace|module|describe|it|test|const|let|var|val|object|record)\b)|=>\s*\{?$|^[.#:[][^;]*\{$/;

function indentOf(line: string): number {
  return line.length - line.trimStart().length;
}

/** The line that opens the code around `index`, such as its function, class or heading. */
export function enclosingLine(lines: readonly string[], index: number, markdown = false): string | null {
  if (markdown) {
    for (let row = index - 1; row >= 0; row -= 1) {
      if (/^#{1,6}\s/.test(lines[row])) return lines[row];
    }
    return null;
  }
  let start = index;
  while (start < lines.length && !lines[start].trim()) start += 1;
  let limit = start < lines.length ? indentOf(lines[start]) : 0;
  let outer: string | null = null;
  for (let row = index - 1; row >= 0 && limit > 0; row -= 1) {
    const text = lines[row].trim();
    if (!text || indentOf(lines[row]) >= limit) continue;
    limit = indentOf(lines[row]);
    // `} else {` or `) {` continue something that starts further up.
    if (/^[)\]}]/.test(text)) {
      limit += 1;
      continue;
    }
    if (DECLARATION.test(text)) return text;
    outer = text;
  }
  return outer;
}
