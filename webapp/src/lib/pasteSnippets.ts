export type PasteSnippet = {
  id: string;
  content: string;
};

export type ParsedPasteMessage = {
  snippets: string[];
  text: string;
};

export type PasteSnippetSummary = {
  preview: string;
  characters: number;
  lines: number;
};

export const DEFAULT_PASTE_SNIPPET_LIMIT = 100;
export const PASTE_SNIPPET_LIMIT_STORAGE_KEY = "pbi-agent.paste-snippet-limit";

const PREVIEW_MAX_CHARACTERS = 80;
const CLOSING_TAG = "</pasted_text";
const ESCAPED_CLOSING_TAG = "&lt;/pasted_text";
const PASTE_BLOCK_PATTERN = /<pasted_text(?:\s+index="\d+")?>\n?([\s\S]*?)\n?<\/pasted_text>/g;

function parseLimit(value: string | null): number | null {
  if (value === null || !/^\d+$/.test(value.trim())) return null;
  const limit = Number(value.trim());
  return Number.isSafeInteger(limit) ? limit : null;
}

/** Character limit above which a text paste becomes a snippet; 0 turns the feature off. */
export function getPasteSnippetLimit(): number {
  try {
    return parseLimit(window.localStorage.getItem(PASTE_SNIPPET_LIMIT_STORAGE_KEY)) ?? DEFAULT_PASTE_SNIPPET_LIMIT;
  } catch {
    return DEFAULT_PASTE_SNIPPET_LIMIT;
  }
}

export function setPasteSnippetLimit(limit: number): void {
  if (!Number.isSafeInteger(limit) || limit < 0) return;
  try {
    window.localStorage.setItem(PASTE_SNIPPET_LIMIT_STORAGE_KEY, String(limit));
  } catch {
    // Storage can be unavailable (private mode, blocked site data); keep the default.
  }
}

export function shouldConvertPaste(text: string, limit: number): boolean {
  if (limit <= 0) return false;
  if (text.trim().length === 0) return false;
  return text.length > limit;
}

function escapeClosingTag(value: string): string {
  return value.split(CLOSING_TAG).join(ESCAPED_CLOSING_TAG);
}

function unescapeClosingTag(value: string): string {
  return value.split(ESCAPED_CLOSING_TAG).join(CLOSING_TAG);
}

/**
 * Append pasted snippets after the typed message as `<pasted_text>` blocks so
 * the model can tell pasted context apart from what the user wrote.
 */
export function serializePasteMessage(
  snippets: ReadonlyArray<Pick<PasteSnippet, "content">>,
  text: string,
): string {
  if (snippets.length === 0) return text;
  const blocks = snippets.map(
    (snippet, index) => `<pasted_text index="${index + 1}">\n${escapeClosingTag(snippet.content)}\n</pasted_text>`,
  );
  return text ? `${text}\n\n${blocks.join("\n")}` : blocks.join("\n");
}

export function parsePasteMessage(content: string): ParsedPasteMessage {
  const snippets: string[] = [];
  if (!content.includes("<pasted_text")) return { snippets, text: content };
  const text = content.replace(PASTE_BLOCK_PATTERN, (_match, body: string) => {
    snippets.push(unescapeClosingTag(body));
    return "";
  });
  return snippets.length > 0 ? { snippets, text: text.trim() } : { snippets, text: content };
}

export function describePasteSnippet(content: string): PasteSnippetSummary {
  const firstLine = content.split(/\r\n|\r|\n/).find((line) => line.trim().length > 0)?.trim() ?? "";
  const preview = firstLine.length > PREVIEW_MAX_CHARACTERS
    ? `${firstLine.slice(0, PREVIEW_MAX_CHARACTERS)}…`
    : firstLine;
  return {
    preview,
    characters: content.length,
    lines: content.length === 0 ? 0 : content.replace(/(\r\n|\r|\n)$/, "").split(/\r\n|\r|\n/).length,
  };
}

export function formatPasteSnippetSize({ characters, lines }: Pick<PasteSnippetSummary, "characters" | "lines">): string {
  const characterLabel = `${characters.toLocaleString("en-US")} ${characters === 1 ? "character" : "characters"}`;
  const lineLabel = `${lines.toLocaleString("en-US")} ${lines === 1 ? "line" : "lines"}`;
  return `${characterLabel} · ${lineLabel}`;
}
