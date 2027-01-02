import { msg } from "@/i18n";
import { parsePasteMessage } from "../../lib/pasteSnippets";
import { parseReplyMessage } from "../../lib/replySnippets";
import type { TimelineMessageItem } from "../../types";
import { answerIndex, isStep, type TimelineTurn } from "./timelineTurns";

function fenced(text: string): string {
  let longest = 2;
  for (const [ticks] of text.matchAll(/`+/g)) longest = Math.max(longest, ticks.length);
  const fence = "`".repeat(longest + 1);
  return `${fence}\n${text}\n${fence}`;
}

function promptMarkdown({ content, imageAttachments = [], fileAttachments = [] }: TimelineMessageItem): string {
  const paste = parsePasteMessage(content);
  const reply = parseReplyMessage(paste.text);
  const names = [...imageAttachments, ...fileAttachments].map(({ name }) => name);
  return [
    ...reply.snippets.map(({ quote, comment }) => `${quote.replace(/^/gm, "> ")}\n\n${comment}`),
    reply.text.trim(),
    ...paste.snippets.map(fenced),
    names.length ? msg("session.markdownAttachments", { value0: names.join(", ") }) : "",
  ].filter(Boolean).join("\n\n");
}

/** What stays on screen once the steps fold: the prompts and their answers. */
export function sessionMarkdown(title: string, turns: readonly TimelineTurn[]): string {
  const parts = [`# ${title}`];
  for (const turn of turns) {
    if (turn.prompt) parts.push(`## ${msg("session.markdownYou")}`, promptMarkdown(turn.prompt));
    const answer = answerIndex(turn);
    const replies = turn.units.flatMap((unit, index) =>
      unit.kind === "message" && unit.item.role === "assistant"
        // A turn that was stopped has no answer, only the notes along the way.
        && (answer === -1 || !isStep(turn, index, answer))
        && unit.item.content.trim() !== "[compacted context]"
        ? [unit.item.content.trim()] : []);
    if (replies.length) parts.push(`## ${msg("session.markdownAgent")}`, ...replies);
  }
  return `${parts.filter(Boolean).join("\n\n")}\n`;
}
