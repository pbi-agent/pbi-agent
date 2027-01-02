import { serializePasteMessage } from "../../lib/pasteSnippets";
import { serializeReplyMessage } from "../../lib/replySnippets";
import type { TimelineItem } from "../../types";
import { sessionMarkdown } from "./sessionMarkdown";
import { createTurnBuilder } from "./timelineTurns";
import { buildRenderUnits } from "./timelineUnits";

function message(role: "user" | "assistant", content: string, extra = {}): TimelineItem {
  return { kind: "message", role, itemId: content, content, markdown: role === "assistant", ...extra };
}
const thinking: TimelineItem = { kind: "thinking", itemId: "t", title: "Thinking", content: "secret plan" };
const turns = (...items: TimelineItem[]) => createTurnBuilder()(buildRenderUnits(items, { showSubAgentCards: true }), false);

it("writes prompts and answers, without the steps", () => {
  expect(sessionMarkdown("Hosting", turns(
    message("user", "Compare hosts"), message("assistant", "Let me look."), thinking, message("assistant", "**Fly** is cheapest."),
  ))).toBe("# Hosting\n\n## You\n\nCompare hosts\n\n## Agent\n\n**Fly** is cheapest.\n");
});

it("keeps the notes of a turn that was stopped", () => {
  expect(sessionMarkdown("Hosting", turns(message("user", "Go"), message("assistant", "Looking."), thinking)))
    .toContain("## Agent\n\nLooking.");
});

it("turns quotes, pasted text and attachments into Markdown", () => {
  const content = serializePasteMessage([{ content: "a ``` b" }], serializeReplyMessage([{ quote: "one\ntwo", comment: "Why?" }], "Explain"));
  expect(sessionMarkdown("T", turns(message("user", content, { imageAttachments: [{ name: "plan.png" }] }))))
    .toBe("# T\n\n## You\n\n> one\n> two\n\nWhy?\n\nExplain\n\n````\na ``` b\n````\n\nAttachments: plan.png\n");
});
