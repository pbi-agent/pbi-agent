import { expect, it } from "vitest";
import type { ToolCallMetadata } from "../../types";
import { lastWorkIntent } from "./timelineWork";

function status(metadata: Partial<ToolCallMetadata>) {
  return lastWorkIntent([{
    kind: "tool_group", itemId: "ask", label: "interact", status: "running",
    items: [{ text: "interact()  running", metadata: { tool_name: "interact", ...metadata } }],
  }])?.text;
}

it.each([
  [{ status: "running", arguments: { title: "Plan" } }, "Waiting for your answer"],
  [{ status: "running", arguments: { mode: "display" } }, "Preparing report"],
  [{ status: "completed", arguments: {}, result: { status: "submitted" } }, "Question answered"],
  [{ status: "completed", arguments: {}, result: { status: "cancelled" } }, "Question cancelled"],
  [{ status: "completed", arguments: { mode: "display" }, result: { status: "displayed" } }, "Report shown"],
  [{ status: "completed", success: false, arguments: {} }, "Question failed"],
  [{ status: "completed", arguments: { help: "input" } }, "Reading component help"],
] as [Partial<ToolCallMetadata>, string][])("describes interact %#", (metadata, text) => {
  expect(status(metadata)).toBe(text);
  expect(status({ ...metadata, arguments: JSON.stringify(metadata.arguments) as never })).toBe(text);
});
