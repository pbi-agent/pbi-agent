import { renderToStaticMarkup } from "react-dom/server";
import { beforeAll, describe, expect, it } from "vitest";
import { MarkdownContent } from "@/components/shared/MarkdownContent";
import { splitMarkdown } from "./markdownBlocks";
import { mendPreview } from "./markdownPreview";
import { loadMathPlugin } from "./mathPlugin";

const DOCUMENTS = {
  mixed: "# Title\nIntro **bold**\nline two\n\nSetext\n---\n\n- a\n- b\n\n  more\n\n- c\n\n1. x\n\n   ```sh\n   ls\n\n   pwd\n   ```\n\n2. y\n\nAfter [l](https://a.b)\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n***\n\nend",
  fences: "Run:\n\n```ts\nconst a = 1;\n\n# not a heading\n\n- not a list\n```\n\nThen\n~~~md\n```\n\ninner\n~~~\n\n````\n```\n\nx\n````\nDone **now**",
  containers: "> quote\n> ```py\n> a\n>\n> b\n> ```\n\n> next\n\n- ```py\n  x\n\n  y\n  ```\n\n10. ```sh\n    ls\n\n    pwd\n    ```\n\nprose\n\n> ```\n> open\n\noutside\n\n- ```\n  open\n\noutside too",
  indented: "Para\n\n    code **x\n\n    more\n\ntext\n\n\tcode\n\n  lead\n\nlast",
  definitions: "See [docs][d] and [^1].\n\nMore\n\n[d]: https://example.com\n\n[^1]: Note\n\nEnd",
  html: "<!-- note\n\n**hidden**\n\n-->\n\nText\n\n<div>\n\n**x**\n\n</div>",
  crlf: "One\r\n\r\n- a\r\n- b\r\n\r\n```\r\nx\r\n\r\ny\r\n```\r\n\r\nTwo",
};

const TRICKY = {
  "fence on a list continuation line": "- a\n  ```py\n  x\n\n```\ndef f():\n\nafter\n```\n\nend",
  "fence left by a shallow line": "- ```py\n x\n ```\n\ntext\n\nmore",
  "nested definition": "[example][foo]\n\n- > [foo]: https://example.com",
  "definition label over two lines": "[a b]\n\n[a\nb]: https://example.com",
  "no-break space line": "One\n\u00a0\nTwo\n\nThree",
  "no-break space after a fence marker": "```\na\n```\u00a0\n\nb\n```\n\nend",
  "fence marker inside HTML": "<div>\n```\n</div>\n\nA\n\n```\ncode\n\nB\n```",
  "deep closer in a quote": "> ```\n>     ```\n> x\n> ```\n\nend",
};

// Seeded, so a failure is reproducible.
function randomDocument(seed: number): string {
  let state = seed * 2654435761 % 4294967296;
  const pick = <T,>(items: T[]): T => {
    state = (state * 1664525 + 1013904223) % 4294967296;
    return items[Math.floor(state / 4294967296 * items.length)];
  };
  const prefixes = ["", "", "", "", " ", "  ", "   ", "    ", "\t", "- ", "1. ", "10. ", "> ", ">", "- > ", "> - ", "  - ", "-     "];
  const bodies = ["", "", "", "text **b**", "```", "```", "```py", "~~~", "````", "$$", "$$x$$", "# H", "---", "- i", "2. n", "| a | b |",
    "|---|---|", "<div>", "</div>", "<!-- c", "-->", "[r]", "[r]: /u", "\u00a0", "``` x", "`c`", "    deep", "***"];
  return Array.from({ length: 3 + seed % 12 }, () => pick(prefixes) + pick(bodies)).join("\n");
}

const html = (content: string, incremental: boolean) =>
  renderToStaticMarkup(<MarkdownContent content={content} incremental={incremental} />);

const codeBlocks = (content: string) => {
  const root = document.createElement("div");
  root.innerHTML = html(content, false);
  return [...root.querySelectorAll("pre")].map(node => node.textContent);
};

// Formulas change which lines belong together, so test with them on.
beforeAll(async () => {
  const math = await loadMathPlugin();
  // Random Markdown can put non-TeX whitespace and accents inside math fences.
  if (Array.isArray(math?.rehypePlugin)) {
    Object.assign(math.rehypePlugin[1], {
      strict: (code: string) => ["unknownSymbol", "mathVsTextAccents"].includes(code) ? "ignore" : "warn",
    });
  }
});

describe("splitMarkdown", () => {
  it.each(Object.entries(TRICKY))("renders %s as the whole at every prefix", (_name, source) => {
    for (let end = 1; end <= source.length; end++) {
      const prefix = source.slice(0, end);
      expect(html(prefix, true), JSON.stringify(prefix)).toBe(html(prefix, false));
    }
  });

  it("renders random documents as the whole", () => {
    const failures = [];
    for (let seed = 1; seed <= Number(process.env.FUZZ ?? 800); seed++) {
      const source = randomDocument(seed);
      if (html(source, true) !== html(source, false)) failures.push(JSON.stringify(source));
    }
    expect(failures.sort((a, b) => a.length - b.length).slice(0, 8)).toEqual([]);
  });

  it.each(Object.entries(DOCUMENTS))("renders every prefix of the %s document as the whole", (_name, source) => {
    for (let end = 1; end <= source.length; end++) {
      const prefix = source.slice(0, end);
      expect(splitMarkdown(prefix).blocks.join("")).toBe(prefix);
      expect(renderToStaticMarkup(<MarkdownContent content={prefix} incremental />), JSON.stringify(prefix))
        .toBe(renderToStaticMarkup(<MarkdownContent content={prefix} />));
    }
  });

  it("never changes code when mending random documents", () => {
    const failures = [];
    for (let seed = 1; seed <= Number(process.env.FUZZ ?? 800); seed++) {
      const source = `${randomDocument(seed)}${["", " 20~25", " foo(**kw", " a[0", "\nSee **b"][seed % 5]}`;
      const mended = codeBlocks(mendPreview(source));
      if (codeBlocks(source).some((code, index) => mended[index] !== code)) failures.push(JSON.stringify(source));
    }
    expect(failures.sort((a, b) => a.length - b.length).slice(0, 8)).toEqual([]);
  });

  it("isolates finished blocks from the growing one", () => {
    expect(splitMarkdown("One\n\n```\na\n\nb\n```\n\n- x\n\n- y\n\nTwo").blocks)
      .toEqual(["One\n\n", "```\na\n\nb\n```\n\n", "- x\n\n- y\n\n", "Two"]);
  });

  it.each([
    ["```py\nx\n\ny", "fence"],
    ["```py\nx\n```\n\ny", null],
    ["- ```py\n  x\n\nleft the list", "fence"],
    ["$$\nx\n\ny", "math"],
    ["$$x$$ and", null],
  ])("reports what is still open in %j", (source, open) => {
    expect(splitMarkdown(source).open).toBe(open);
  });
});
