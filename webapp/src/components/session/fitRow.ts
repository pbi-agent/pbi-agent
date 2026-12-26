/**
 * Keeps a row on one line. It gives up details in steps, least important first,
 * until the rest fits. In the row, `data-drop="3"` goes at step 3,
 * `data-instead="3"` comes at step 3, and `data-crop` names get shorter, but
 * never more than they have to. See `fit-row.css`.
 */
const STEPS = 9;
/** Room for a letter or two next to the dots. */
const MIN_NAME = 40;

/** Parts that fold away with an animation count as what they are going to be. */
function widthOf(part: Element): number {
  if (part.getAttribute("data-slot") !== "status-fold") return part.getBoundingClientRect().width;
  return part.hasAttribute("data-shown") ? part.firstElementChild?.scrollWidth ?? 0 : 0;
}

function neededWidth(row: HTMLElement): number {
  const { columnGap, paddingLeft, paddingRight } = getComputedStyle(row);
  const [gap, left, right] = [columnGap, paddingLeft, paddingRight].map((value) => Number.parseFloat(value) || 0);
  const parts = [...row.children].map(widthOf);
  return parts.reduce((sum, width) => sum + width, left + right + gap * Math.max(0, parts.length - 1));
}

function squeeze(row: HTMLElement, step: number) {
  row.setAttribute("data-squeeze", Array.from({ length: step }, (_, index) => index + 1).join(" "));
}

/** Names share the room that is left, or what is still missing. */
function shareRoom(row: HTMLElement, left: number) {
  const names = [...row.querySelectorAll<HTMLElement>("[data-crop]")]
    .map((name) => ({ name, short: name.getBoundingClientRect().width }))
    .filter(({ short }) => short > 0);
  row.setAttribute("data-uncropped", "");
  const sizes = names.map(({ name, short }) => ({ key: name.dataset.crop, short, full: name.getBoundingClientRect().width }));
  row.removeAttribute("data-uncropped");
  const wanted = sizes.reduce((sum, { short, full }) => sum + full - short, 0);
  const taken = sizes.reduce((sum, { short }) => sum + short, 0);
  for (const { key, short, full } of sizes) {
    const width = left >= wanted ? Math.ceil(full) + 1
      : left >= 0 ? short + (full - short) * (left / wanted)
      : Math.max(MIN_NAME, short * (1 + left / taken));
    // Rounded up, because a name that lacks a fraction of a pixel already loses letters.
    row.style.setProperty(`--crop-${key}`, `${(Math.ceil(width * 10) / 10).toFixed(1)}px`);
  }
}

function fit(row: HTMLElement) {
  const room = row.clientWidth;
  if (!room) return;
  row.removeAttribute("style");
  row.setAttribute("data-measuring", "");
  const leftAt = (step: number) => {
    squeeze(row, step);
    return room - neededWidth(row);
  };
  // Every step is narrower than the one before, so halving finds the first that fits.
  let [first, last] = [0, STEPS];
  while (first < last) {
    const middle = Math.floor((first + last) / 2);
    if (leftAt(middle) >= -0.5) last = middle;
    else first = middle + 1;
  }
  shareRoom(row, leftAt(first));
  row.removeAttribute("data-measuring");
}

/** Use as the `ref` of the row. Everything happens before the browser paints, so nothing flickers. */
export function fitRow(row: HTMLElement | null) {
  if (!row) return undefined;
  const update = () => fit(row);
  const sizes = new ResizeObserver(update);
  sizes.observe(row);
  const content = new MutationObserver(update);
  content.observe(row, { subtree: true, childList: true, characterData: true, attributeFilter: ["data-shown"] });
  update();
  return () => {
    sizes.disconnect();
    content.disconnect();
  };
}
