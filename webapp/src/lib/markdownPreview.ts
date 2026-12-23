import remend, { type RemendOptions } from "remend";
import { splitMarkdown } from "./markdownBlocks";

const PREVIEW_REPAIR: RemendOptions = {
  linkMode: "text-only",
  // Would hide everything after a literal `<x` until a `>` arrives.
  htmlTags: false,
  katex: false,
  pendingInlineMarkers: true,
  // Link repair also emits image placeholders; hold images back until complete.
  handlers: [{
    name: "pending-image",
    priority: 25,
    handle: text => text.replace(/!\[(?:(?!!\[)[\s\S])*\]\(streamdown:incomplete-image\)$/, ""),
  }],
};

const DIVIDER = /^ *([-*_])(?:[ \t]*\1){2,}[ \t]*$/;

/**
 * Whether prose lines may include indented code. Only lines nested directly
 * under the list item above them are known not to be code.
 */
function mayHoldIndentedCode(text: string): boolean {
  let itemContent = -Infinity;
  return text.split("\n").some((line) => {
    const indent = /^ */.exec(line)![0].length;
    const nested = indent >= itemContent && indent < itemContent + 4;
    itemContent = DIVIDER.test(line) ? -Infinity : /^ *(?:[-*+]|\d{1,9}[.)]) {1,4}(?=[^ ])/.exec(line)?.[0].length ?? -Infinity;
    return (indent >= 4 && !nested) || /^ *\t|(?:[-*+]|\d[.)]|>)(?: {5}| *\t)/.test(line);
  });
}

/**
 * Closes unfinished formatting at the end of a streamed answer. Only the
 * trailing prose is mended: code, including indented code, and the offsets of
 * the source before it stay as they are.
 */
export function mendPreview(source: string): string {
  const { blocks, open, closedAt } = splitMarkdown(source);
  if (open === "fence") return source;
  const blockStart = source.length - blocks[blocks.length - 1].length;
  if (open === "math") {
    return source.slice(0, blockStart) + remend(source.slice(blockStart), { ...PREVIEW_REPAIR, katex: true });
  }
  // Start after the last blank line or closed fence, whichever comes later.
  const lastBlank = /^[\s\S]*\n[ \t]*\r?\n/.exec(source)?.[0].length ?? 0;
  const start = Math.max(blockStart, lastBlank, closedAt);
  const tail = source.slice(start);
  // A fence marker left here is literal text or a deeper list's code.
  if (mayHoldIndentedCode(tail) || /```|~~~/.test(tail)) return source;
  return source.slice(0, start) + remend(tail, PREVIEW_REPAIR);
}
