import type { AgentMentionItem, FileMentionItem, SkillMentionItem, SlashCommandItem } from "../../types";
import { TOKEN_BOUNDARY_PATTERN } from "./promptHighlights";

type ActiveCompletionRange = {
  start: number;
  end: number;
  query: string;
};

export function parseActiveMention(
  text: string,
  cursorIndex: number,
): ActiveCompletionRange | null {
  if (cursorIndex < 0 || cursorIndex > text.length) {
    return null;
  }

  let tokenStart = cursorIndex;
  while (tokenStart > 0 && !TOKEN_BOUNDARY_PATTERN.test(text[tokenStart - 1])) {
    tokenStart -= 1;
  }
  let tokenEnd = cursorIndex;
  while (tokenEnd < text.length && !TOKEN_BOUNDARY_PATTERN.test(text[tokenEnd])) {
    tokenEnd += 1;
  }

  if (text[tokenStart] !== "@" || text[tokenStart + 1] === "/") {
    return null;
  }
  if (tokenStart > 0 && !TOKEN_BOUNDARY_PATTERN.test(text[tokenStart - 1])) {
    return null;
  }

  const candidate = text.slice(tokenStart + 1, cursorIndex);
  return {
    start: tokenStart,
    end: tokenEnd,
    query: candidate.replaceAll("\\ ", " "),
  };
}

export function parseActiveSkillTag(
  text: string,
  cursorIndex: number,
): ActiveCompletionRange | null {
  if (cursorIndex < 0 || cursorIndex > text.length) {
    return null;
  }

  let tokenStart = cursorIndex;
  while (tokenStart > 0 && !TOKEN_BOUNDARY_PATTERN.test(text[tokenStart - 1])) {
    tokenStart -= 1;
  }
  let tokenEnd = cursorIndex;
  while (tokenEnd < text.length && !TOKEN_BOUNDARY_PATTERN.test(text[tokenEnd])) {
    tokenEnd += 1;
  }

  if (text[tokenStart] !== "$") {
    return null;
  }
  const nextCharacter = text[tokenStart + 1] ?? "";
  if (["(", "{"].includes(nextCharacter) || /\d/.test(nextCharacter)) {
    return null;
  }
  if (tokenStart > 0 && !TOKEN_BOUNDARY_PATTERN.test(text[tokenStart - 1])) {
    return null;
  }

  return {
    start: tokenStart,
    end: tokenEnd,
    query: text.slice(tokenStart + 1, cursorIndex),
  };
}

export function parseActiveSlashCommand(
  text: string,
  cursorIndex: number,
): ActiveCompletionRange | null {
  if (cursorIndex <= 0 || cursorIndex > text.length || !text.startsWith("/")) {
    return null;
  }

  const firstWhitespaceIndex = text.search(/\s/);
  const commandEnd = firstWhitespaceIndex >= 0 ? firstWhitespaceIndex : text.length;
  if (cursorIndex > commandEnd) {
    return null;
  }

  return {
    start: 0,
    end: cursorIndex,
    query: text.slice(1, cursorIndex),
  };
}

function escapeMentionPath(path: string): string {
  return path.replaceAll(" ", "\\ ");
}

function replaceTextRange(
  text: string,
  start: number,
  end: number,
  replacement: string,
): { nextInput: string; nextCursor: number } {
  const safeStart = Math.max(0, Math.min(start, text.length));
  const safeEnd = Math.max(safeStart, Math.min(end, text.length));
  const prefix = text.slice(0, safeStart);
  const suffix = text.slice(safeEnd);
  const insertion = suffix.startsWith(" ") ? replacement : `${replacement} `;
  return {
    nextInput: `${prefix}${insertion}${suffix}`,
    nextCursor: safeStart + insertion.length,
  };
}

export function buildMentionReplacement(
  item: FileMentionItem,
  skillNamesByPath: ReadonlyMap<string, string>,
  currentText: string,
  currentCursor: number,
): { nextInput: string; nextCursor: number } | null {
  const currentMention = parseActiveMention(currentText, currentCursor);
  if (!currentMention) {
    return null;
  }

  // Tagging a skill's SKILL.md becomes the `$skill` tag for that skill.
  const skillName = skillNamesByPath.get(item.path);
  return replaceTextRange(
    currentText,
    currentMention.start,
    currentMention.end,
    skillName ? `$${skillName}` : `@${escapeMentionPath(item.path)}`,
  );
}

export function buildSkillReplacement(
  item: SkillMentionItem,
  currentText: string,
  currentCursor: number,
): { nextInput: string; nextCursor: number } | null {
  const currentSkill = parseActiveSkillTag(currentText, currentCursor);
  if (!currentSkill) {
    return null;
  }

  return replaceTextRange(
    currentText,
    currentSkill.start,
    currentSkill.end,
    `$${item.name}`,
  );
}

export function buildAgentReplacement(
  item: AgentMentionItem,
  currentText: string,
  currentCursor: number,
): { nextInput: string; nextCursor: number } | null {
  const currentMention = parseActiveMention(currentText, currentCursor);
  if (!currentMention) {
    return null;
  }

  return replaceTextRange(
    currentText,
    currentMention.start,
    currentMention.end,
    `@${item.name} (agent)`,
  );
}

export function buildSlashReplacement(
  item: SlashCommandItem,
  currentText: string,
  currentCursor: number,
): { nextInput: string; nextCursor: number } | null {
  const currentSlash = parseActiveSlashCommand(currentText, currentCursor);
  if (!currentSlash) {
    return null;
  }

  return replaceTextRange(currentText, 0, currentSlash.end, item.name);
}
