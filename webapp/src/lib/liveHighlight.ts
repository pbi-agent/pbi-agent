import { useEffect, useState } from "react";
import type { BundledLanguage, BundledTheme, GrammarState, HighlighterGeneric, ThemedToken } from "shiki";

/**
 * Highlights code while it streams. Grammars tokenize line by line, so finished
 * lines are tokenized once and only the unfinished last line is redone.
 */
type Highlighter = HighlighterGeneric<BundledLanguage, BundledTheme>;
export type LiveCode = {
  /** Finished lines, each highlighted once. */
  rows: ThemedToken[][];
  /** Tokens of the unfinished last line, or null while `rest` is plain. */
  tail: ThemedToken[] | null;
  /** Source after the finished lines. */
  rest: string;
};
type LiveState = LiveCode & {
  value: string;
  prefix: string;
  grammarState?: GrammarState;
  /** What `grammarState` belongs to. */
  grammar?: ReturnType<Highlighter["getLanguage"]>;
};

const THEMES = { light: "github-light", dark: "github-dark" } as const;
// Catching up on a long block is spread over several tasks to keep typing smooth.
const LINES_PER_PASS = 200;
const MAX_LINE_LENGTH = 2000;
const EMPTY: LiveState = { value: "", prefix: "", rows: [], tail: null, rest: "" };

const highlighters = new Map<string, Highlighter | null>();

async function loadHighlighter(language: string): Promise<Highlighter | null> {
  if (!highlighters.has(language)) {
    let highlighter: Highlighter | null = null;
    try {
      const { getSingletonHighlighter } = await import("shiki");
      highlighter = await getSingletonHighlighter({
        langs: [language as BundledLanguage],
        themes: Object.values(THEMES),
      });
    } catch {
      // Unknown language or missing chunk: the code stays plain.
    }
    highlighters.set(language, highlighter);
  }
  return highlighters.get(language) ?? null;
}

function passEnd(value: string, from: number, end: number): number {
  let position = from;
  for (let line = 0; line < LINES_PER_PASS && position < end; line++) {
    position = value.indexOf("\n", position) + 1;
  }
  return position;
}

export function advance(highlighter: Highlighter, language: string, previous: LiveState, value: string): LiveState {
  // Shiki builds a grammar again when a language that it can embed arrives, such
  // as Python for Markdown. A state of the old one does not fit the new one.
  const grammar = highlighter.getLanguage(language);
  const goesOn = previous.grammar === grammar && value.startsWith(previous.prefix);
  let { prefix, rows, grammarState } = goesOn ? previous : EMPTY;
  const tokenize = (code: string) => highlighter.codeToTokens(code, {
    lang: language as BundledLanguage,
    themes: THEMES,
    defaultColor: false,
    grammarState,
    tokenizeMaxLineLength: MAX_LINE_LENGTH,
  });
  const linesEnd = value.lastIndexOf("\n") + 1;
  const end = passEnd(value, prefix.length, linesEnd);
  if (end > prefix.length) {
    const added = tokenize(value.slice(prefix.length, end));
    // The final newline yields an empty row that belongs to the next line.
    rows = rows.concat(added.tokens.slice(0, -1));
    grammarState = added.grammarState;
    prefix = value.slice(0, end);
  }
  const rest = value.slice(end);
  const tail = end === linesEnd && rest.length <= MAX_LINE_LENGTH ? tokenize(rest).tokens[0] ?? [] : null;
  return { value, prefix, rows, grammarState, grammar, tail, rest };
}

export function useLiveHighlight(value: string, language: string | undefined): LiveCode | null {
  const [loaded, setLoaded] = useState<{ language: string; highlighter: Highlighter | null }>();
  // Shiki accepts text for tokenization but has no grammar for getLanguage().
  const active = Boolean(language && language !== "text" && value);
  useEffect(() => {
    if (!active || !language) return;
    let cancelled = false;
    void loadHighlighter(language).then((highlighter) => {
      if (!cancelled) setLoaded({ language, highlighter });
    });
    return () => {
      cancelled = true;
    };
  }, [active, language]);

  const highlighter = !active || !language ? null
    : loaded?.language === language ? loaded.highlighter
    : highlighters.get(language) ?? null;
  const [stored, setStored] = useState<{ language?: string; state: LiveState }>({ state: EMPTY });
  let state = stored.language === language ? stored.state : EMPTY;
  if (highlighter && language && state.value !== value) {
    state = advance(highlighter, language, state, value);
    setStored({ language, state });
  }

  const behind = highlighter !== null && state.rest.includes("\n");
  useEffect(() => {
    if (!behind || !highlighter || !language) return;
    const timer = setTimeout(() => {
      setStored(({ state: latest }) => ({ language, state: advance(highlighter, language, latest, latest.value) }));
    }, 0);
    return () => clearTimeout(timer);
  }, [behind, highlighter, language, state]);

  return highlighter ? state : null;
}
