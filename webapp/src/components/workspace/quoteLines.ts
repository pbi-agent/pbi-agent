import { formatCodeQuote } from "@/lib/codeQuote";

/** Marks the text of a file, with its path as the value. */
export const QUOTE_ATTRIBUTE = "data-quote-path";

type LineElement = HTMLElement & { dataset: { line: string; n?: string } };

export function linesIn(element: Element): LineElement[] {
  return [...element.querySelectorAll<LineElement>("[data-line][data-n]")];
}

function lineOf(node: Node | null): LineElement | null {
  const element = node instanceof Element ? node : node?.parentElement;
  return element?.closest<LineElement>("[data-line][data-n]") ?? null;
}

function sideOf(line: Element): string | undefined {
  return line.closest<HTMLElement>("[data-side]")?.dataset.side;
}

const SIGNS: Record<string, string> = { added: "+ ", removed: "- " };

/** Quotes whole lines. With removed ones among them, signs tell the versions apart. */
export function quoteLines(path: string, lines: readonly LineElement[]): string {
  const signed = lines.some((line) => line.dataset.line === "removed");
  const numbered = lines.filter((line) => line.dataset.line !== "removed");
  const numbers = (numbered.length ? numbered : lines).map((line) => Number(line.dataset.n));
  const text = lines.map((line) => {
    const code = (line.querySelector("code")?.textContent ?? "").replace(/\n$/, "");
    return signed ? `${SIGNS[line.dataset.line] ?? "  "}${code}` : code;
  }).join("\n");
  return formatCodeQuote({
    path, text, lines: numbers.length ? { start: Math.min(...numbers), end: Math.max(...numbers) } : null,
  });
}

/** Lines from one to another within the same file and the same side, in either direction. */
export function linesBetween(from: LineElement, to: LineElement): LineElement[] {
  const root = from.closest(`[${QUOTE_ATTRIBUTE}]`);
  if (!root || !root.contains(to) || sideOf(from) !== sideOf(to)) return [from];
  const lines = linesIn(root).filter((line) => sideOf(line) === sideOf(from));
  const [start, end] = [lines.indexOf(from), lines.indexOf(to)].sort((left, right) => left - right);
  return lines.slice(start, end + 1);
}

/** Quote of the text selected inside a file, or null when the selection is somewhere else. */
export function quoteSelection(selection: Selection): string | null {
  const [anchor, focus] = [selection.anchorNode, selection.focusNode];
  const element = anchor instanceof Element ? anchor : anchor?.parentElement;
  const root = element?.closest(`[${QUOTE_ATTRIBUTE}]`);
  const path = root?.getAttribute(QUOTE_ATTRIBUTE);
  if (!root || !path || !root.contains(focus)) return null;
  const text = selection.toString().trim();
  if (!text) return null;
  const from = lineOf(anchor);
  const to = lineOf(focus);
  // Rendered text has no line numbers.
  if (!from || !to) return formatCodeQuote({ path, lines: null, text });
  // Part of one line is quoted as it was selected.
  if (from === to) {
    const line = Number(from.dataset.n);
    return formatCodeQuote({ path, lines: { start: line, end: line }, text });
  }
  return quoteLines(path, linesBetween(from, to));
}
