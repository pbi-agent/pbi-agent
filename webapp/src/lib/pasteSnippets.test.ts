import {
  DEFAULT_PASTE_SNIPPET_LIMIT,
  PASTE_SNIPPET_LIMIT_STORAGE_KEY,
  describePasteSnippet,
  formatPasteSnippetSize,
  getPasteSnippetLimit,
  parsePasteMessage,
  serializePasteMessage,
  setPasteSnippetLimit,
  shouldConvertPaste,
} from "./pasteSnippets";
import { parseReplyMessage, serializeReplyMessage } from "./replySnippets";

afterEach(() => {
  window.localStorage.removeItem(PASTE_SNIPPET_LIMIT_STORAGE_KEY);
  vi.restoreAllMocks();
});

describe("paste snippet limit", () => {
  it("defaults to 100 when nothing is stored", () => {
    expect(DEFAULT_PASTE_SNIPPET_LIMIT).toBe(100);
    expect(getPasteSnippetLimit()).toBe(100);
  });

  it.each(["", "abc", "-5", "1.5", "12px"])("falls back to 100 for the invalid stored value %j", (value) => {
    window.localStorage.setItem(PASTE_SNIPPET_LIMIT_STORAGE_KEY, value);
    expect(getPasteSnippetLimit()).toBe(100);
  });

  it("returns a stored whole number, including 0", () => {
    setPasteSnippetLimit(250);
    expect(window.localStorage.getItem(PASTE_SNIPPET_LIMIT_STORAGE_KEY)).toBe("250");
    expect(getPasteSnippetLimit()).toBe(250);
    setPasteSnippetLimit(0);
    expect(getPasteSnippetLimit()).toBe(0);
  });

  it("ignores invalid values on save", () => {
    setPasteSnippetLimit(40);
    setPasteSnippetLimit(-1);
    setPasteSnippetLimit(2.5);
    expect(getPasteSnippetLimit()).toBe(40);
  });

  it("falls back to 100 when storage throws", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    expect(getPasteSnippetLimit()).toBe(100);
  });
});

describe("shouldConvertPaste", () => {
  it("keeps exactly the limit inline and converts one character more", () => {
    expect(shouldConvertPaste("a".repeat(100), 100)).toBe(false);
    expect(shouldConvertPaste("a".repeat(101), 100)).toBe(true);
  });

  it("never converts when the limit is 0 or the text is only whitespace", () => {
    expect(shouldConvertPaste("a".repeat(5000), 0)).toBe(false);
    expect(shouldConvertPaste(" \n".repeat(200), 100)).toBe(false);
  });
});

describe("serializePasteMessage / parsePasteMessage", () => {
  it("returns the typed text unchanged without snippets", () => {
    expect(serializePasteMessage([], "hello")).toBe("hello");
    expect(parsePasteMessage("hello <b>")).toEqual({ snippets: [], text: "hello <b>" });
  });

  it("appends indexed blocks after the typed text", () => {
    expect(serializePasteMessage([{ content: "first" }, { content: "second" }], "Look at this")).toBe(
      'Look at this\n\n<pasted_text index="1">\nfirst\n</pasted_text>\n<pasted_text index="2">\nsecond\n</pasted_text>',
    );
  });

  it("serializes snippet-only messages as blocks only", () => {
    expect(serializePasteMessage([{ content: "only" }], "")).toBe('<pasted_text index="1">\nonly\n</pasted_text>');
  });

  it("round-trips content with <, & and a literal closing tag verbatim", () => {
    const content = 'if (a < b && c > d) {\n  log("</pasted_text>");\n}\n';
    const serialized = serializePasteMessage([{ content }, { content: "<tag attr=\"x\">&amp;</tag>" }], "typed");
    expect(serialized).toContain("a < b && c > d");
    expect(serialized).toContain("&lt;/pasted_text>");
    expect(parsePasteMessage(serialized)).toEqual({
      snippets: [content, "<tag attr=\"x\">&amp;</tag>"],
      text: "typed",
    });
  });

  it("keeps reply-snippet XML inside a paste intact and parses alongside reply snippets", () => {
    const replyLike = '<reply_snippet index="1">\n<quoted_text>\nq\n</quoted_text>\n<user_comment>\nc\n</user_comment>\n</reply_snippet>';
    const sent = serializePasteMessage(
      [{ content: replyLike }],
      serializeReplyMessage([{ quote: "quoted", comment: "comment" }], "typed"),
    );
    const parsedPaste = parsePasteMessage(sent);
    expect(parsedPaste.snippets).toEqual([replyLike]);
    const parsedReply = parseReplyMessage(parsedPaste.text);
    expect(parsedReply.snippets).toEqual([{ quote: "quoted", comment: "comment" }]);
    expect(parsedReply.text).toBe("typed");
  });
});

describe("describePasteSnippet", () => {
  it("uses the first non-empty line as preview and counts characters and lines", () => {
    const content = "\n  first line here  \nsecond\nthird";
    expect(describePasteSnippet(content)).toEqual({
      preview: "first line here",
      characters: content.length,
      lines: 4,
    });
  });

  it("does not count a trailing newline as an extra line", () => {
    expect(describePasteSnippet("one\ntwo\n").lines).toBe(2);
    expect(describePasteSnippet("one\ntwo\n\n").lines).toBe(3);
  });

  it("cuts long previews to 80 characters", () => {
    const summary = describePasteSnippet("x".repeat(200));
    expect(summary.preview).toBe(`${"x".repeat(80)}…`);
  });

  it("formats size with separators and singular forms", () => {
    expect(formatPasteSnippetSize({ characters: 1234, lines: 12 })).toBe("1,234 characters · 12 lines");
    expect(formatPasteSnippetSize({ characters: 1, lines: 1 })).toBe("1 character · 1 line");
  });
});
