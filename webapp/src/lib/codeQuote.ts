/**
 * Code that a comment refers to. Its first line says where it is, so both the
 * reader and the model can find it: `src/app.ts:12-18`.
 */
export type CodeQuote = {
  path: string;
  lines: { start: number; end: number } | null;
  text: string;
};

const LOCATION = /^([^\s:][^:\n]*?)(?::(\d+)(?:-(\d+))?)?$/;
const EXTENSION = /\.[A-Za-z0-9_-]{1,12}$/;

/** Tells a file from the first line of a quoted answer. */
function namesFile(path: string, numbered: boolean): boolean {
  const named = EXTENSION.test(path);
  if (numbered) return named || path.includes("/");
  return /\s/.test(path) ? named && path.includes("/") : named || path.includes("/");
}

export function formatLocation({ path, lines }: Pick<CodeQuote, "path" | "lines">): string {
  if (!lines) return path;
  return lines.end > lines.start ? `${path}:${lines.start}-${lines.end}` : `${path}:${lines.start}`;
}

export function formatCodeQuote(quote: CodeQuote): string {
  return `${formatLocation(quote)}\n${quote.text}`;
}

export function parseCodeQuote(quote: string): CodeQuote | null {
  const cut = quote.indexOf("\n");
  if (cut === -1) return null;
  const match = LOCATION.exec(quote.slice(0, cut));
  if (!match || !namesFile(match[1], match[2] !== undefined)) return null;
  const start = match[2] ? Number(match[2]) : null;
  return {
    path: match[1],
    lines: start === null ? null : { start, end: match[3] ? Number(match[3]) : start },
    text: quote.slice(cut + 1),
  };
}
