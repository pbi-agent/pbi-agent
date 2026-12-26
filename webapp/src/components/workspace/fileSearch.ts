/** Finds files by a few typed letters, best match first. */

export type FileMatch<Item> = {
  item: Item;
  /** Positions in the path that were matched. */
  hits: ReadonlySet<number>;
};

const NAME = 1_000;
const PATH = 500;
const LETTERS_IN_NAME = 300;
const WORD_START = 12;
const NEIGHBOR = 6;

function startsWord(path: string, index: number): boolean {
  if (index === 0) return true;
  const before = path[index - 1];
  if (/[^\p{L}\p{N}]/u.test(before)) return true;
  // `SessionPage`: capitals start a word.
  return /\p{Ll}/u.test(before) && /\p{Lu}/u.test(path[index]);
}

type Hit = { score: number; positions: number[] };

function range(start: number, length: number): number[] {
  return Array.from({ length }, (_, index) => start + index);
}

/** Letters in order with gaps, such as `sespg` in `SessionPage`. Prefers the starts of words. */
function lettersInOrder(path: string, lower: string, term: string, from: number): Hit | null {
  const positions: number[] = [];
  let at = from;
  for (const letter of term) {
    let next = lower.indexOf(letter, at);
    if (next === -1) return null;
    if (next !== at || !positions.length) {
      for (let index = next; index !== -1; index = lower.indexOf(letter, index + 1)) {
        if (!startsWord(path, index)) continue;
        // Skipping ahead to a word start must leave enough letters for the rest.
        const rest = term.slice(positions.length + 1);
        let probe = index + 1;
        const fits = [...rest].every((char) => {
          probe = lower.indexOf(char, probe) + 1;
          return probe > 0;
        });
        if (fits) next = index;
        break;
      }
    }
    positions.push(next);
    at = next + 1;
  }
  const spread = positions[positions.length - 1] - positions[0] - term.length + 1;
  const bonus = positions.reduce((sum, position, index) => (
    sum + (startsWord(path, position) ? WORD_START : 0) + (index && position === positions[index - 1] + 1 ? NEIGHBOR : 0)
  ), 0);
  return { score: bonus - spread, positions };
}

function matchTerm(path: string, lower: string, term: string): Hit | null {
  const name = path.lastIndexOf("/") + 1;
  const inName = lower.indexOf(term, name);
  if (inName !== -1) {
    const left = path.length - name - term.length;
    return {
      score: NAME - Math.min(left, 100) + (startsWord(path, inName) ? 60 : 0) + (inName === name ? 60 : 0),
      positions: range(inName, term.length),
    };
  }
  const inPath = lower.lastIndexOf(term);
  if (inPath !== -1) return { score: PATH + (startsWord(path, inPath) ? 40 : 0), positions: range(inPath, term.length) };
  const letters = lettersInOrder(path, lower, term, name);
  if (letters) return { score: LETTERS_IN_NAME + letters.score, positions: letters.positions };
  return lettersInOrder(path, lower, term, 0);
}

/** Files that match every word of the query. */
export function searchFiles<Item extends { path: string }>(items: readonly Item[], query: string, limit = 80): FileMatch<Item>[] {
  const terms = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!terms.length) return [];
  const found: (FileMatch<Item> & { score: number })[] = [];
  for (const item of items) {
    const lower = item.path.toLowerCase();
    const hits = terms.map((term) => matchTerm(item.path, lower, term));
    if (!hits.every((hit) => hit !== null)) continue;
    found.push({
      item,
      hits: new Set(hits.flatMap((hit) => hit.positions)),
      score: hits.reduce((sum, hit) => sum + hit.score, 0) - item.path.length / 100,
    });
  }
  return found
    .sort((left, right) => right.score - left.score || left.item.path.localeCompare(right.item.path))
    .slice(0, limit);
}
