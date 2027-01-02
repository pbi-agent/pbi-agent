const BLOCKS = "p, li, td, th, pre, blockquote, h1, h2, h3, h4, h5, h6, div";

/** Every place `query` stands in the messages on screen. Steps that are folded away are not part of it. */
export function findInTranscript(root: HTMLElement, query: string): Range[] {
  const words = query.trim().split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  const pattern = new RegExp(words.map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("\\s+"), "gi");
  return Array.from(root.querySelectorAll<HTMLElement>("[data-timeline-content]"))
    .flatMap((message) => findInMessage(message, pattern));
}

function findInMessage(message: HTMLElement, pattern: RegExp): Range[] {
  // Formatting splits a sentence into several nodes, so search them as one text.
  const nodes: { node: Node; start: number }[] = [];
  let text = "";
  let block: Element | null = null;
  const walker = document.createTreeWalker(message, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    const parent = node.parentElement;
    if (!node.nodeValue || parent?.closest("style, script, .sr-only")) continue;
    const nextBlock = parent?.closest(BLOCKS) ?? null;
    // No match may run from one paragraph into the next.
    if (block && nextBlock !== block) text += "\0";
    block = nextBlock;
    nodes.push({ node, start: text.length });
    text += node.nodeValue;
  }
  let cursor = 0;
  return Array.from(text.matchAll(pattern), (match) => {
    const end = match.index + match[0].length;
    const range = document.createRange();
    while (cursor + 1 < nodes.length && nodes[cursor + 1].start <= match.index) cursor += 1;
    range.setStart(nodes[cursor].node, match.index - nodes[cursor].start);
    while (cursor + 1 < nodes.length && nodes[cursor + 1].start < end) cursor += 1;
    range.setEnd(nodes[cursor].node, end - nodes[cursor].start);
    return range;
  });
}

/** Keeps a match clear of the search field, which floats over the top of the transcript. */
const TOP_MARGIN = 56;

/** Scrolls the transcript, and whatever clips the match inside of it. */
export function revealMatch(range: Range, viewport: HTMLElement): void {
  for (let box = range.startContainer.parentElement; box && viewport.contains(box); box = box.parentElement) {
    const match = range.getBoundingClientRect();
    const frame = box.getBoundingClientRect();
    const top = frame.top + (box === viewport ? TOP_MARGIN : 0);
    if (box.scrollHeight > box.clientHeight && (match.top < top || match.bottom > frame.bottom)) {
      box.scrollTop += match.top - frame.top - box.clientHeight / 2;
    }
    if (box.scrollWidth > box.clientWidth && (match.left < frame.left || match.right > frame.right)) {
      box.scrollLeft += match.left - frame.left - box.clientWidth / 2;
    }
  }
}
