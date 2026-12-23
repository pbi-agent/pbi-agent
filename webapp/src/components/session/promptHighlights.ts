export const TOKEN_BOUNDARY_PATTERN = /[\s()[\]{}'"`,;]/;

// Only change color: the overlay must match the textarea's glyph positions.
export const HIGHLIGHT_COLORS = {
  command: "text-usage-emerald",
  shell: "text-usage-amber",
  mention: "text-usage-blue",
  skill: "text-usage-violet",
  agent: "text-usage-cyan",
};

type HighlightSegment = {
  kind: "text" | keyof typeof HIGHLIGHT_COLORS;
  text: string;
};

type HighlightValidators = {
  skillNames: Set<string>;
  isFileKnown: (token: string) => boolean;
  isShellMode: boolean;
};

function findNextHighlightCandidate(
  text: string,
  cursor: number,
): { start: number; kind: "mention" | "skill" | "agent"; end: number } | null {
  for (let index = cursor; index < text.length; index += 1) {
    const character = text[index];
    if (character !== "@" && character !== "$") continue;
    const previous = index > 0 ? text[index - 1] : " ";
    if (index > 0 && !TOKEN_BOUNDARY_PATTERN.test(previous)) continue;
    const next = text[index + 1] ?? "";
    if (character === "@") {
      if (next === "/" || next === "") continue;
      let end = index + 1;
      while (end < text.length) {
        if (text[end] === "\\" && text[end + 1] === " ") {
          end += 2;
          continue;
        }
        if (TOKEN_BOUNDARY_PATTERN.test(text[end])) break;
        end += 1;
      }
      if (text.slice(end, end + 8) === " (agent)") {
        return { start: index, kind: "agent", end: end + 8 };
      }
      return { start: index, kind: "mention", end };
    }
    if (next === "" || next === "(" || next === "{" || /\d/.test(next)) continue;
    let end = index + 1;
    while (end < text.length && /[A-Za-z0-9_-]/.test(text[end])) end += 1;
    return { start: index, kind: "skill", end };
  }
  return null;
}

function appendHighlightSegment(segments: HighlightSegment[], segment: HighlightSegment): void {
  if (segment.kind === "text" && segment.text.length === 0) return;
  const previous = segments.at(-1);
  if (previous?.kind === "text" && segment.kind === "text") {
    previous.text += segment.text;
    return;
  }
  segments.push(segment);
}

export function collectComposerFileTokens(text: string, shellMode: boolean): string[] {
  if (shellMode) return [];
  const tokens = new Set<string>();
  let cursor = 0;
  while (cursor < text.length) {
    const candidate = findNextHighlightCandidate(text, cursor);
    if (!candidate) break;
    if (candidate.kind === "mention") {
      tokens.add(text.slice(candidate.start + 1, candidate.end).replaceAll("\\ ", " "));
    }
    cursor = candidate.end;
  }
  return Array.from(tokens);
}

export function parsePromptHighlights(
  text: string,
  { skillNames, isFileKnown, isShellMode: shellMode }: HighlightValidators,
): HighlightSegment[] {
  const segments: HighlightSegment[] = [];
  let cursor = 0;
  if (shellMode) {
    // Shell arguments can contain $variables and @paths, not composer tags.
    const start = text.indexOf("!");
    const command = text.slice(start).match(/^![ \t]*\S*/)?.[0] ?? "!";
    appendHighlightSegment(segments, { kind: "text", text: text.slice(0, start) });
    segments.push({ kind: "shell", text: command });
    appendHighlightSegment(segments, { kind: "text", text: text.slice(start + command.length) });
    return segments;
  }

  const slash = text.match(/^\/[\w-][\w.:-]*(?=\s|$)/);
  if (slash) {
    segments.push({ kind: "command", text: slash[0] });
    cursor = slash[0].length;
  }

  while (cursor < text.length) {
    const candidate = findNextHighlightCandidate(text, cursor);
    if (!candidate) {
      appendHighlightSegment(segments, { kind: "text", text: text.slice(cursor) });
      break;
    }
    appendHighlightSegment(segments, { kind: "text", text: text.slice(cursor, candidate.start) });

    const tokenText = text.slice(candidate.start, candidate.end);
    const shouldHighlight = candidate.kind === "agent" || (
      candidate.kind === "skill"
        ? skillNames.has(tokenText.slice(1))
        : isFileKnown(tokenText.slice(1).replaceAll("\\ ", " "))
    );
    appendHighlightSegment(segments, {
      kind: shouldHighlight ? candidate.kind : "text",
      text: tokenText,
    });
    cursor = candidate.end;
  }

  return segments.length > 0 ? segments : [{ kind: "text", text }];
}
