type RegionKind = "fence" | "math";
/** An unclosed fence or formula, and how its lines are nested. */
type Region = { kind: RegionKind; marker: string; container: "none" | "list" | "quote"; indent: number };

export type MarkdownSplit = {
  blocks: string[];
  /** What the end of the source is still inside of. */
  open: RegionKind | null;
  /** Offset just after the last closed fence or formula. */
  closedAt: number;
};

// Markdown counts only spaces and tabs as blank; `trim` and `\s` also match
// no-break spaces, which are ordinary text.
const BLANK = /^[ \t]*$/;
const LIST_ITEM = /^ {0,3}(?:[-*+]|\d{1,9}[.)])(?:[ \t]|$)/;
const INDENTED = /^(?: {4}| {0,3}\t)/;
const REGION_OPEN = /^( {0,3})((?:(?:[-*+]|\d{1,9}[.)]) {1,4}|> ?)*)(?:(`{3,})[^`]*|(~{3,}).*|(\${2,})[^$]*)$/;
// A fence marker inside an HTML block is not a fence, so its lines are not tracked.
const HTML_BLOCK = /^[ \t>]*(?:(?:[-*+]|\d{1,9}[.)])[ \t]+[ \t>]*)*<(?![a-z][a-z0-9+.-]*:)[a-z/!?]/i;

// Formulas nested this deep may swallow the lines that follow them.
const DEEP_MATH = /^(?: {4}| {0,3}\t|[ \t]*(?:[-*+]|\d{1,9}[.)])(?: {5}| *\t)).*\$\$/;

/** The region `line` opens, or "ambiguous" when its nesting is not tracked here. */
function openRegion(line: string, afterList: boolean): Region | "ambiguous" | null {
  const match = REGION_OPEN.exec(line);
  if (HTML_BLOCK.test(line)) return "ambiguous";
  if (!match) return afterList && DEEP_MATH.test(line) ? "ambiguous" : null;
  const [, lead, prefix, backticks, tildes, dollars] = match;
  const marker = backticks ?? tildes ?? dollars;
  const kind = dollars ? "math" : "fence";
  if (prefix.includes(">")) {
    const simple = /^> ?$/.test(prefix) && !(afterList && lead);
    return simple ? { kind, marker, container: "quote", indent: 0 } : "ambiguous";
  }
  if (prefix) return { kind, marker, container: "list", indent: lead.length + prefix.length };
  // After a list, an indented fence may continue its last item.
  if (afterList && lead) return { kind, marker, container: "list", indent: lead.length };
  return { kind, marker, container: "none", indent: 0 };
}

/** `line` without its container, or null when it does not continue the region. */
function regionLine(region: Region, line: string): string | null {
  if (region.container === "none") return line;
  if (region.container === "quote") {
    const content = /^ {0,3}> ?/.exec(line);
    return content ? line.slice(content[0].length) : null;
  }
  if (BLANK.test(line)) return "";
  return line.startsWith(" ".repeat(region.indent)) ? line.slice(region.indent) : null;
}

function closesRegion(region: Region, line: string): boolean {
  const marker = /^ {0,3}(`+|~+|\$+)[ \t]*$/.exec(line)?.[1];
  return marker !== undefined && marker[0] === region.marker[0] && marker.length >= region.marker.length;
}

function* sourceLines(source: string) {
  for (let start = 0; start < source.length;) {
    const newline = source.indexOf("\n", start);
    const end = newline < 0 ? source.length : newline + 1;
    yield { start, end, line: source.slice(start, newline < 0 ? end : newline).replace(/\r$/, "") };
    start = end;
  }
}

/**
 * Splits Markdown into blocks that parse the same alone as in the whole text.
 * Boundaries are deliberately conservative: a blank line, then an unindented
 * line that cannot continue the block above. Text whose nesting is unclear
 * stays in one block. Joining the blocks restores the source, and text
 * appended to it only changes the last blocks.
 */
export function splitMarkdown(source: string): MarkdownSplit {
  const blocks: string[] = [];
  let region: Region | null = null;
  let blockStart = 0;
  let closedAt = 0;
  // Leading blank lines belong to the first block.
  let afterBlank = false;
  let hasContent = false;
  // The parser reads some list markers as text after a list or indented code.
  let keepsLists = false;
  let hasList = false;
  let whole = /\r(?!\n)/.test(source);

  for (const { start, end, line } of sourceLines(source)) {
    if (region) {
      const content = regionLine(region, line);
      // The list or quote ended before its fence did.
      if (content === null) return { blocks: [source], open: "fence", closedAt };
      if (closesRegion(region, content)) {
        region = null;
        closedAt = end;
      }
      continue;
    }
    if (BLANK.test(line)) {
      afterBlank = hasContent;
      continue;
    }
    if (afterBlank && /^[^ \t]/.test(line) && !(keepsLists && LIST_ITEM.test(line))) {
      blocks.push(source.slice(blockStart, start));
      blockStart = start;
      hasList = false;
      keepsLists = false;
    }
    afterBlank = false;
    hasContent = true;
    hasList ||= LIST_ITEM.test(line);
    keepsLists ||= hasList || INDENTED.test(line);
    // Definitions apply to the whole message.
    whole ||= line.includes("]:");
    const opened = openRegion(line, hasList);
    if (opened === "ambiguous") return { blocks: [source], open: "fence", closedAt };
    region = opened;
  }
  blocks.push(source.slice(blockStart));
  return { blocks: whole ? [source] : blocks, open: region?.kind ?? null, closedAt };
}
