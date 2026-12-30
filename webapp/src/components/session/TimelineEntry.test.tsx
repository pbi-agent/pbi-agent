import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

const { highlightCodeMock } = vi.hoisted(() => ({
  highlightCodeMock:
    vi.fn<(code: string, language: string) => Promise<string | null>>(
      () => Promise.resolve(null),
    ),
}));

vi.mock("@/lib/shiki-highlighter", () => ({
  highlightCode: highlightCodeMock,
}));

vi.mock("../../api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api")>();
  return {
    ...actual,
    searchSkillMentions: vi.fn(),
  };
});

import { renderWithProviders } from "../../test/render";
import { createRef } from "react";
import { SessionActionsContext } from "./sessionActions";
import { OpenWorkspaceFileLinkContext } from "./workspaceFileLinks";
import { ReplySelectionPopover, type ReplyPopoverHandle } from "./ReplySelectionPopover";
import { TimelineEntry } from "./TimelineEntry";
import { searchSkillMentions } from "../../api";
import { resetSkillCatalogForTest } from "../../hooks/useSkillCatalog";
import { TooltipProvider } from "../ui/tooltip";
import type { TimelineMessageItem } from "../../types";

function renderTimelineEntry(item: TimelineMessageItem, props: Partial<Parameters<typeof TimelineEntry>[0]> = {}) {
  return render(<TimelineEntry item={item} {...props} />, {
    wrapper: TooltipProvider,
  });
}

beforeEach(() => {
  resetSkillCatalogForTest();
  vi.mocked(searchSkillMentions).mockResolvedValue({ items: [] });
});

function mockClipboardWrite(reject = false) {
  const writeText = reject
    ? vi.fn().mockRejectedValue(new Error("denied"))
    : vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: { writeText },
  });
  return writeText;
}

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  highlightCodeMock.mockReset();
  highlightCodeMock.mockImplementation(() => Promise.resolve(null));
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: undefined,
  });
});

it("loads assistant screenshots via workspace media without rewriting external images", () => {
  renderTimelineEntry({
    kind: "message", itemId: "proof", role: "assistant", markdown: true,
    content: [
      "![Proof](.worktrees/chat-images/preview-proof/overview.png)",
      "![Spaced](./my%20image.png)",
      "![Remote](https://example.com/image.png)",
      "![API](/api/images/test.png)",
    ].join("\n"),
  });
  const proof = screen.getByAltText("Proof");
  expect(proof).toHaveAttribute("src", "/api/files/media?path=.worktrees%2Fchat-images%2Fpreview-proof%2Foverview.png");
  expect(screen.getByAltText("Spaced")).toHaveAttribute("src", "/api/files/media?path=my+image.png");
  expect(screen.getByAltText("Remote")).toHaveAttribute("src", "https://example.com/image.png");
  expect(screen.getByAltText("API")).toHaveAttribute("src", "/api/images/test.png");
  fireEvent.error(proof);
  expect(screen.getByText("Image unavailable: Proof")).toBeInTheDocument();
});

it("shows sent files, previews text and retains expired filenames", async () => {
  const user = userEvent.setup();
  renderTimelineEntry({
    kind: "message", itemId: "files", role: "user", content: "Review", markdown: false,
    fileAttachments: [
      { name: "notes.txt", upload_id: "1", mime_type: "text/plain", byte_count: 12, preview_url: "/api/uploads/1" },
      { name: "old.zip", upload_id: "2", mime_type: "application/octet-stream", byte_count: 0, preview_url: "" },
    ],
  });
  expect(screen.getByText("old.zip")).toBeVisible();
  expect(screen.getByText("File expired")).toBeVisible();
  expect(screen.getByRole("link", { name: "Download notes.txt" })).toHaveAttribute("href", "/api/uploads/1?download=true");
  await user.click(screen.getByRole("button", { name: "Preview notes.txt" }));
  expect(screen.getByRole("dialog", { name: "notes.txt" }).querySelector("iframe")).toHaveAttribute("src", "/api/uploads/1");
});

it("opens sent attachments in chat and navigates to the next upload", async () => {
  const user = userEvent.setup();
  renderTimelineEntry({
    kind: "message",
    itemId: "photos",
    role: "user",
    content: "Compare",
    markdown: false,
    imageAttachments: ["a.png", "b.png"].map((name) => ({
      name, upload_id: name, mime_type: "image/png", byte_count: 12, preview_url: `/uploads/${name}`,
    })),
  });
  await user.click(screen.getByRole("link", { name: "Preview a.png" }));
  const dialog = screen.getByRole("dialog", { name: "a.png" });
  await user.click(screen.getByRole("button", { name: "Enlarge image" }));
  expect(dialog).toHaveTextContent("200%");
  await user.click(screen.getByRole("button", { name: "Next image" }));
  expect(dialog.querySelector("img")).toHaveAttribute("src", "/uploads/b.png");
  expect(dialog).toHaveTextContent("100%");
});

it("renders the compacted context marker with the opening separator only", () => {
  const item: TimelineMessageItem = {
    kind: "message",
    itemId: "compact-system",
    role: "assistant",
    content: "[compacted context]",
    markdown: true,
  };

  const { container } = renderTimelineEntry(item);

  expect(screen.queryByText("[compacted context]")).not.toBeInTheDocument();
  expect(screen.getByText("compacted context")).toHaveAttribute(
    "data-compaction-label",
  );
  expect(container.querySelector('[data-timeline-item-id="compact-system"]')).toHaveAttribute(
    "data-timeline-entry",
    "compaction",
  );
  expect(container.querySelectorAll('[data-slot="separator"]')).toHaveLength(1);
  expect(container.querySelector("[data-timeline-content]")).not.toBeInTheDocument();
});

it("renders the closing separator after the compaction summary block", () => {
  const item: TimelineMessageItem = {
    kind: "message",
    itemId: "compact-summary",
    role: "assistant",
    content: "[compacted context — reference only] summary\n\n## Details\nMore context.",
    markdown: true,
  };

  const { container } = renderTimelineEntry(item);

  expect(screen.getByText(/summary/)).toBeInTheDocument();
  expect(container.querySelector('[data-timeline-item-id="compact-summary"]')).toHaveAttribute(
    "data-timeline-entry",
    "assistant",
  );
  expect(container.querySelector('[data-timeline-entry="compaction-summary-end"]')).toBeInTheDocument();
  expect(container.querySelectorAll('[data-slot="separator"]')).toHaveLength(1);
});

it("links identical assistant answers to their own runs, not other messages", () => {
  const answer: TimelineMessageItem = {
    kind: "message", itemId: "msg-1", role: "assistant", content: "Done", markdown: true,
  };
  renderWithProviders(<>
    <TimelineEntry item={{ ...answer, turnRunId: "run-a" }} />
    <TimelineEntry item={{ ...answer, itemId: "msg-2", turnRunId: "run-b" }} />
    <TimelineEntry item={{ ...answer, itemId: "msg-3" }} />
    <TimelineEntry item={{ ...answer, itemId: "msg-4", role: "user", turnRunId: "wrong" }} />
  </>);
  expect(screen.getAllByRole("link", { name: "Analyze run" }).map((link) => link.getAttribute("href")))
    .toEqual(["/dashboard/runs/run-a", "/dashboard/runs/run-b"]);
});

it("offers fork conversation for persisted assistant messages", async () => {
  const user = userEvent.setup();
  const onForkMessage = vi.fn();
  const item: TimelineMessageItem = {
    kind: "message",
    itemId: "msg-2",
    messageId: "msg-2",
    role: "assistant",
    content: "answer",
    markdown: true,
  };

  renderTimelineEntry(item, { onForkMessage });

  await user.click(screen.getByRole("button", { name: "Fork conversation" }));

  expect(onForkMessage).toHaveBeenCalledWith("msg-2");
});

it("hides fork conversation for unpersisted messages", () => {
  const item: TimelineMessageItem = {
    kind: "message",
    itemId: "message-1",
    role: "assistant",
    content: "live",
    markdown: true,
  };

  renderTimelineEntry(item, { onForkMessage: vi.fn() });

  expect(screen.queryByRole("button", { name: "Fork conversation" })).not.toBeInTheDocument();
});

it("hides fork conversation for user messages", () => {
  const item: TimelineMessageItem = {
    kind: "message",
    itemId: "msg-3",
    messageId: "msg-3",
    role: "user",
    content: "hello",
    markdown: false,
  };

  renderTimelineEntry(item, { onForkMessage: vi.fn() });

  expect(screen.queryByRole("button", { name: "Fork conversation" })).not.toBeInTheDocument();
});

it("keeps sent commands and links in the original text flow and opens workspace paths", async () => {
  const user = userEvent.setup();
  const open = vi.fn(() => true);
  const content = "/commit @LICENSE  @reviewer (agent)";
  const { container } = render(
    <OpenWorkspaceFileLinkContext.Provider value={open}>
      <TimelineEntry item={{ kind: "message", itemId: "user", role: "user", content, filePaths: ["LICENSE"], markdown: false }} />
    </OpenWorkspaceFileLinkContext.Provider>, { wrapper: TooltipProvider },
  );
  expect(container.querySelector("[data-user-text]")?.textContent).toBe(content);
  expect(screen.getByText("/commit")).toHaveClass("text-usage-emerald");
  expect(screen.getByText("@reviewer (agent)")).toHaveClass("text-usage-cyan");
  const link = screen.getByRole("button", { name: "@LICENSE" });
  expect(link).toHaveClass("text-usage-blue");
  await user.click(link);
  expect(open).toHaveBeenCalledWith("LICENSE");
});

it("opens a whole-turn reply, returns focus on Escape and attaches only after confirmation", async () => {
  const user = userEvent.setup();
  const ref = createRef<ReplyPopoverHandle>();
  const add = vi.fn();
  render(
    <SessionActionsContext.Provider value={{ suggest: vi.fn(), reply: (quote, button) => ref.current?.open(quote, button) }}>
      <ReplySelectionPopover ref={ref} onAddReply={add} />
      <TimelineEntry item={{ kind: "message", itemId: "a", role: "assistant", content: "An answer", markdown: true }} />
    </SessionActionsContext.Provider>, { wrapper: TooltipProvider },
  );
  const trigger = screen.getByRole("button", { name: "Reply to turn" });
  await user.click(trigger);
  expect(screen.getByLabelText("Reply comment")).toHaveFocus();
  await user.keyboard("{Escape}");
  expect(trigger).toHaveFocus();
  expect(add).not.toHaveBeenCalled();
  await user.keyboard("{Enter}");
  await user.type(screen.getByLabelText("Reply comment"), "More details{Enter}");
  expect(add).toHaveBeenCalledWith("An answer", "More details");
});

it("highlights file and installed skill tags in user turn content", async () => {
  vi.mocked(searchSkillMentions).mockResolvedValue({
    items: [{ name: "compress", description: "Compress", path: ".agents/skills/compress/SKILL.md" }],
  });
  const item: TimelineMessageItem = {
    kind: "message",
    itemId: "msg-tags",
    messageId: "msg-tags",
    role: "user",
    content: "Summarize src/main.py with $compress",
    markdown: false,
    filePaths: ["src/main.py"],
  };

  const { container } = renderTimelineEntry(item);

  expect(container.querySelector('[data-special-tag="file"]')).toHaveTextContent("src/main.py");
  expect(container.querySelector('[data-special-tag="skill"]')).not.toBeInTheDocument();
  await waitFor(() => {
    expect(container.querySelector('[data-special-tag="skill"]')).toHaveTextContent("$compress");
  });
});

it("keeps unknown skill tags in user turn content plain", async () => {
  vi.mocked(searchSkillMentions).mockResolvedValue({
    items: [{ name: "compress", description: "Compress", path: ".agents/skills/compress/SKILL.md" }],
  });
  const item: TimelineMessageItem = {
    kind: "message",
    itemId: "msg-unknown-skill",
    messageId: "msg-unknown-skill",
    role: "user",
    content: "Use $notaskill then $compress",
    markdown: false,
  };

  const { container } = renderTimelineEntry(item);

  await waitFor(() => {
    expect(container.querySelector('[data-special-tag="skill"]')).toHaveTextContent("$compress");
  });
  expect(container.querySelector("[data-user-text]")).toHaveTextContent(
    "Use $notaskill then $compress",
  );
  expect(container.querySelectorAll('[data-special-tag="skill"]')).toHaveLength(1);
});

it("copies user turn content from the hover action row", async () => {
  const user = userEvent.setup();
  const writeText = mockClipboardWrite();
  const item: TimelineMessageItem = {
    kind: "message",
    itemId: "msg-4",
    messageId: "msg-4",
    role: "user",
    content: "hello\nworld",
    markdown: false,
  };

  const { container } = renderTimelineEntry(item);

  expect(container.querySelector("[data-timeline-actions]")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Copy turn" }));

  expect(writeText).toHaveBeenCalledWith("hello\nworld");
  expect(await screen.findByRole("button", { name: "Copied" })).toBeInTheDocument();
});

it("shows a temporary check icon after copying a turn", async () => {
  const user = userEvent.setup();
  const setTimeoutSpy = vi.spyOn(window, "setTimeout");
  mockClipboardWrite();
  const item: TimelineMessageItem = {
    kind: "message",
    itemId: "msg-copy-feedback",
    messageId: "msg-copy-feedback",
    role: "user",
    content: "copy me",
    markdown: false,
  };

  renderTimelineEntry(item);

  await user.click(screen.getByRole("button", { name: "Copy turn" }));

  const copiedButton = await screen.findByRole("button", { name: "Copied" });
  expect(copiedButton.querySelector(".lucide-check")).toBeInTheDocument();
  expect(setTimeoutSpy.mock.calls.some(([, delay]) => delay === 3000)).toBe(true);
});

it("copies assistant turn markdown source from the hover action row", async () => {
  const user = userEvent.setup();
  const writeText = mockClipboardWrite();
  const item: TimelineMessageItem = {
    kind: "message",
    itemId: "msg-5",
    messageId: "msg-5",
    role: "assistant",
    content: "**Answer** with markdown",
    markdown: true,
  };

  renderTimelineEntry(item);

  await user.click(screen.getByRole("button", { name: "Copy turn" }));

  expect(writeText).toHaveBeenCalledWith("**Answer** with markdown");
  const copy = await screen.findByRole("button", { name: "Copied" });
  // Returning to the tab would restore focus and reopen the tooltip.
  expect(copy).not.toHaveFocus();

  act(() => copy.focus());
  expect(screen.getByRole("tooltip")).toHaveTextContent("Copied");
  await user.keyboard("{Enter}");
  expect(writeText).toHaveBeenCalledTimes(2);
  expect(copy).toHaveFocus();
});

it("copies code block snippets without copying the full turn", async () => {
  const user = userEvent.setup();
  const writeText = mockClipboardWrite();
  const item: TimelineMessageItem = {
    kind: "message",
    itemId: "msg-6",
    messageId: "msg-6",
    role: "assistant",
    content: "Intro\n\n```ts\nconst value = 1;\n```\n\nOutro",
    markdown: true,
  };

  renderTimelineEntry(item);

  await user.click(screen.getByRole("button", { name: "Copy snippet" }));

  expect(writeText).toHaveBeenCalledWith("const value = 1;");
});

it("renders fenced code snippets with detected language chrome", async () => {
  const item: TimelineMessageItem = {
    kind: "message",
    itemId: "msg-code-language",
    messageId: "msg-code-language",
    role: "assistant",
    content:
      "Absolutely — snippets:\n\n```markdown\nThis is a brief sentence for markdown formatting testing.\n```\n\n```python\nfirst = \"Hello\"\nsecond = \"world\"\nmessage = first + \" \" + second\nprint(message)\n```",
    markdown: true,
  };

  const { container } = renderTimelineEntry(item);
  const snippets = container.querySelectorAll("[data-markdown-code-snippet]");

  expect(snippets).toHaveLength(2);
  expect(snippets[0]).toHaveAttribute("data-language", "markdown");
  expect(snippets[0]?.querySelector("[data-markdown-code-language]"))
    .toHaveTextContent("markdown");
  expect(snippets[0]?.querySelector('[data-language="markdown"]'))
    .toHaveTextContent("This is a brief sentence for markdown formatting testing.");
  expect(snippets[1]).toHaveAttribute("data-language", "python");
  expect(snippets[1]?.querySelector("[data-markdown-code-language]"))
    .toHaveTextContent("python");
  expect(snippets[1]?.querySelector('[data-language="python"]'))
    .toHaveTextContent('first = "Hello"');
  await waitFor(() => {
    expect(highlightCodeMock).toHaveBeenCalledWith(
      'first = "Hello"\nsecond = "world"\nmessage = first + " " + second\nprint(message)',
      "python",
    );
  });
});

it("copies rendered markdown tables as readable tsv snippets", async () => {
  const user = userEvent.setup();
  const writeText = mockClipboardWrite();
  const item: TimelineMessageItem = {
    kind: "message",
    itemId: "msg-7",
    messageId: "msg-7",
    role: "assistant",
    content: "| Name | Value |\n| --- | --- |\n| Alpha | 1 |\n| Beta | 2 |",
    markdown: true,
  };

  renderTimelineEntry(item);

  await user.click(screen.getByRole("button", { name: "Copy snippet" }));

  expect(writeText).toHaveBeenCalledWith("Name\tValue\nAlpha\t1\nBeta\t2");
});

it("copies wide markdown tables as full tsv snippets", async () => {
  const user = userEvent.setup();
  const writeText = mockClipboardWrite();
  const longCell = "Evidence gathered from notebooks, scripts and configs. ".repeat(8).trim();
  const item: TimelineMessageItem = {
    kind: "message",
    itemId: "msg-7b",
    messageId: "msg-7b",
    role: "assistant",
    content: [
      "| Question | Evidence from the workspace | My assessment |",
      "| --- | --- | --- |",
      `| Reproducible? | ${longCell} | Mostly |`,
    ].join("\n"),
    markdown: true,
  };

  renderTimelineEntry(item);

  await user.click(screen.getByRole("button", { name: "Copy snippet" }));

  expect(writeText).toHaveBeenCalledWith(
    `Question\tEvidence from the workspace\tMy assessment\nReproducible?\t${longCell}\tMostly`,
  );
});

it("copies rendered markdown block snippets only", async () => {
  const user = userEvent.setup();
  const writeText = mockClipboardWrite();
  const item: TimelineMessageItem = {
    kind: "message",
    itemId: "msg-8",
    messageId: "msg-8",
    role: "assistant",
    content: "> quoted **note**",
    markdown: true,
  };

  renderTimelineEntry(item);

  await user.click(screen.getByRole("button", { name: "Copy snippet" }));

  expect(writeText).toHaveBeenCalledWith("quoted note");
});

it("shows a non-blocking copy failure state", async () => {
  const user = userEvent.setup();
  const writeText = mockClipboardWrite(true);
  const item: TimelineMessageItem = {
    kind: "message",
    itemId: "msg-9",
    messageId: "msg-9",
    role: "user",
    content: "cannot copy",
    markdown: false,
  };

  renderTimelineEntry(item);

  await user.click(screen.getByRole("button", { name: "Copy turn" }));

  expect(writeText).toHaveBeenCalledWith("cannot copy");
  expect(await screen.findByRole("button", { name: "Copy failed" })).toBeInTheDocument();
});

it("renders pasted_text blocks of a user message as snippet cards instead of raw tags", async () => {
  const user = userEvent.setup();
  const pasted = "Traceback (most recent call last):\n  File \"a.py\", line 1, in <module>\nValueError: x < y && z";
  const item: TimelineMessageItem = {
    kind: "message",
    itemId: "msg-pasted",
    messageId: "msg-pasted",
    role: "user",
    content: `Why does this fail?\n\n<pasted_text index="1">\n${pasted}\n</pasted_text>\n<pasted_text index="2">\nsecond snippet\n</pasted_text>`,
    markdown: false,
  };

  const { container } = renderTimelineEntry(item);

  const cards = screen.getAllByTestId("paste-snippet-card");
  expect(cards).toHaveLength(2);
  expect(cards[0]).toHaveTextContent("Traceback (most recent call last):");
  expect(cards[0]).toHaveTextContent(`${pasted.length} characters, 3 lines`);
  expect(screen.queryByRole("button", { name: "Remove pasted text" })).not.toBeInTheDocument();
  expect(container.querySelector("[data-user-text]")).toHaveTextContent(/^Why does this fail\?$/);
  expect(container.textContent).not.toContain("<pasted_text");
  expect(container.textContent).not.toContain("</pasted_text>");

  await user.click(screen.getAllByRole("button", { name: "View pasted text" })[0]);
  await screen.findByRole("dialog", { name: "Pasted text" });
  expect(screen.getByTestId("paste-snippet-full-text").textContent).toBe(pasted);
});

const visualMessage = (content: string): Extract<TimelineMessageItem, { kind: "message" }> => ({
  kind: "message", role: "assistant", itemId: "answer", markdown: true, content,
});

it("releases successive Mermaid holds on render failure and reduced motion", async () => {
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
  const media = window.matchMedia("(prefers-reduced-motion: reduce)");
  const match = vi.spyOn(window, "matchMedia").mockReturnValue({ ...media, matches: true });
  const content = "~~~mermaid\ninvalid\n~~~\n\nBetween\n\n```mermaid\ngraph TD\nA[Start] --> B[End]\n```\nAfter";
  try {
    renderTimelineEntry({ ...visualMessage(content), transient: true }, { streaming: true });
    expect(screen.queryByText("Between")).toBeNull();
    expect(await screen.findByText("Between")).toBeVisible();
    expect(screen.queryByText("After")).toBeNull();
    expect(await screen.findByText("After")).toBeVisible();
    expect(screen.getByText("Start").closest("svg")).toBeInTheDocument();
  } finally {
    match.mockRestore();
  }
});

it("holds Mermaid behind a skeleton until a real closing fence and SVG are ready", async () => {
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
  const open = "```mermaid\ngraph TD\nA[Start] --> B[End]";
  const preview = (content: string) => ({ ...visualMessage(content), transient: true });
  const { container, rerender } = renderTimelineEntry(preview(open), { streaming: true });
  expect(screen.getByLabelText("Preparing diagram")).toBeVisible();
  expect(container).not.toHaveTextContent("graph TD");
  rerender(<TimelineEntry item={preview(open + "\n``")} streaming />);
  expect(screen.getByLabelText("Preparing diagram")).toBeVisible();
  rerender(<TimelineEntry item={preview(open + "\n```")} streaming />);
  expect(screen.getByLabelText("Preparing diagram")).toBeVisible();
  expect(container).not.toHaveTextContent("graph TD");
  const svg = (await screen.findByText("Start")).closest("svg");
  expect(svg).toBeInTheDocument();
  rerender(<TimelineEntry item={visualMessage(open + "\n```\n\nDone")} />);
  expect(screen.getByText("Start").closest("svg")).toBe(svg);
});

it("keeps citation links mounted and highlights code before its fence closes", async () => {
  const url = "https://example.com/";
  const evidence = { sources: new Map([[url, { url, title: "Documentation", snippet: "", domain: "example.com" }]]), files: new Set<string>() };
  const start = `[Docs](${url})\n\n~~~python\nprint`;
  const { rerender } = renderTimelineEntry(visualMessage(start), { streaming: true, evidence });
  const link = screen.getByText("Docs");
  const code = start + "(42)";
  rerender(<TimelineEntry item={visualMessage(code)} evidence={evidence} streaming />);
  expect(screen.getByText("Docs")).toBe(link);
  const block = () => document.querySelector("[data-code-block]");
  expect(block()?.textContent).toBe("print(42)");
  await waitFor(() => expect(block()).toHaveAttribute("data-code-block", "live"));
  const line = document.querySelector(".line");
  expect(screen.queryByRole("button", { name: "Download snippet" })).toBeNull();
  rerender(<TimelineEntry item={visualMessage(code + "\n~~~")} evidence={evidence} streaming />);
  expect(screen.getByRole("button", { name: "Download snippet" })).toBeInTheDocument();
  rerender(<TimelineEntry item={visualMessage(code + "\n~~~")} evidence={evidence} />);
  expect(document.querySelector(".line")).toBe(line);
  expect(highlightCodeMock).not.toHaveBeenCalled();
});

it.each(["    ~~~", "\t~~~", "> ~~~"])("keeps streaming when %j is code content", async (line) => {
  const code = `~~~python\nprint(42)\n${line}`;
  const { rerender } = renderTimelineEntry(visualMessage(code), { streaming: true });
  expect(screen.queryByRole("button", { name: "Download snippet" })).toBeNull();
  rerender(<TimelineEntry item={visualMessage(code + "\n   ~~~~")} streaming />);
  expect(screen.getByRole("button", { name: "Download snippet" })).toBeInTheDocument();
  await waitFor(() => expect(document.querySelector("[data-code-block]")).toHaveAttribute("data-code-block", "live"));
  expect(document.querySelector("[data-code-block]")?.textContent).toBe(`print(42)\n${line}`);
});

it("highlights explicitly closed code inside a streaming blockquote", () => {
  renderTimelineEntry(visualMessage("> ```python\n> print(42)\n> ```"), { streaming: true });
  expect(highlightCodeMock).toHaveBeenCalledWith("print(42)", "python");
});

it("waits for the closing visual fence and keeps local table state while prose streams", async () => {
  const start = 'Intro\n\n```visual\n{"kind":"table","label":"Checks","options":["Suite"],"rows":[["CLI"]]}';
  const { rerender } = renderTimelineEntry(visualMessage(start), { streaming: true });
  expect(screen.getByRole("status", { name: "Preparing visual" })).toBeVisible();
  expect(screen.queryByText(/Checks/)).toBeNull();
  const complete = start + "\n```";
  rerender(<TimelineEntry item={visualMessage(complete)} streaming />);
  fireEvent.click(await screen.findByRole("button", { name: "Card view" }));
  rerender(<TimelineEntry item={visualMessage(complete + "\n\nConclusion")} />);
  expect(screen.getByRole("button", { name: "Table view" })).toBeVisible();
  expect(screen.getByText("Intro")).toBeVisible();
  expect(screen.getByText("Conclusion")).toBeVisible();
});

it("renders multiple saved visual blocks and isolates invalid or interrupted source", async () => {
  const content = [
    '```visual\n{"kind":"kpi","label":"Passed","default":42}\n```',
    '```visual\n{"kind":"text"}\n```',
    '~~~visual\n{"title":"Build","fields":[{"kind":"progress","label":"Ready","default":85}]}\n~~~',
    '```visual\n{"kind":"metric","label":"Incomplete","default":1}',
  ].join("\n\n");
  const { rerender } = renderTimelineEntry(visualMessage(content));
  expect(await screen.findByText("Passed")).toBeVisible();
  expect(screen.getByText("Build")).toBeVisible();
  expect(screen.getByRole("progressbar", { name: "Ready" })).toBeVisible();
  expect(screen.getAllByText(/Visual unavailable/)).toHaveLength(2);
  expect(screen.getAllByText(/View source/)).toHaveLength(2);
  expect(screen.queryByText("Incomplete")).toBeNull();
  fireEvent.click(screen.getAllByText(/Visual unavailable/)[0]);
  expect(screen.getByText('{"kind":"text"}')).toBeVisible();
  rerender(<TimelineEntry item={{ ...visualMessage(content), role: "notice" }} />);
  expect(screen.queryByText("Passed")).toBeNull();
  expect(screen.queryByRole("progressbar")).toBeNull();
});

it("reveals the same burst faster when generation is quicker", async () => {
  vi.useFakeTimers();
  try {
    async function progress(interval: number) {
      const preview = (content: string) => ({ ...visualMessage(content), transient: true });
      const { container, rerender, unmount } = renderTimelineEntry(preview("Start"), { streaming: true });
      vi.advanceTimersByTime(interval);
      rerender(<TimelineEntry item={preview("Start" + " more".repeat(20))} streaming />);
      await act(() => vi.advanceTimersByTime(96));
      const length = container.querySelector("p")!.textContent.length;
      unmount();
      return length;
    }
    expect(await progress(64)).toBeGreaterThan(await progress(1000));
  } finally {
    vi.useRealTimers();
  }
});

it("paces bursts through commit and replaces stale queued prose on revision", async () => {
  vi.useFakeTimers();
  try {
    const preview = (content: string) => ({ ...visualMessage(content), transient: true });
    const { container, rerender } = renderTimelineEntry(preview("Start"), { streaming: true });
    const text = () => container.querySelector("p")?.textContent ?? "";
    const burst = "Start" + " 👋🏽 more words".repeat(12);
    rerender(<TimelineEntry item={preview(burst)} streaming />);
    await act(() => vi.advanceTimersByTime(96));
    expect(text().length).toBeGreaterThan(5);
    expect(text().length).toBeLessThan(burst.length);
    expect(burst.startsWith(text())).toBe(true);
    const partial = text();
    rerender(<TimelineEntry item={visualMessage(burst)} />);
    expect(text()).toBe(partial);
    await act(() => vi.advanceTimersByTime(2000));
    expect(text()).toBe(burst);
    rerender(<TimelineEntry item={preview(burst + burst)} streaming />);
    rerender(<TimelineEntry item={preview("Replacement")} streaming />);
    await act(() => vi.advanceTimersByTime(2000));
    expect(text()).toBe("Replacement");
  } finally {
    vi.useRealTimers();
  }
});

it("stages only appended prose, keeps earlier reveals mounted and settles on commit", () => {
  const preview = (content: string) => ({ ...visualMessage(content), transient: true });
  const { container, rerender } = renderTimelineEntry(preview("Hello"), { streaming: true });
  const first = screen.getByText("Hello");
  expect(first).toHaveClass("stream-prose");
  const content = "Hello again 👋🏽 world";
  rerender(<TimelineEntry item={preview(content)} streaming />);
  expect(screen.getByText("Hello")).toBe(first);
  expect(container.querySelector("p")?.textContent).toBe(content);
  expect(screen.getByText("world").style.getPropertyValue("--reveal-delay")).toBe("40ms");
  rerender(<TimelineEntry item={visualMessage(content)} streaming />);
  expect(container.querySelector(".stream-prose")).toBeNull();
  expect(container.querySelector("p")?.textContent).toBe(content);
  // The same nodes stay mounted, so a selection in them survives the commit.
  expect(screen.getByText("Hello")).toBe(first);
});

it("keeps settled paragraphs mounted when they gain text as the next one starts", () => {
  const preview = (content: string) => ({ ...visualMessage(content), transient: true });
  const { container, rerender } = renderTimelineEntry(preview("Hello"), { streaming: true });
  const first = screen.getByText("Hello");
  rerender(<TimelineEntry item={preview("Hello world\n\nNext")} streaming />);
  expect(screen.getByText("Hello")).toBe(first);
  const paragraphs = [...container.querySelectorAll("p")];
  expect(paragraphs.map(p => p.textContent)).toEqual(["Hello world", "Next"]);
  expect(paragraphs[0].querySelector(".stream-prose")).toBeNull();
});

it.each([
  ["a literal less-than sign", "Check x <y then go on.\n\nMore", "Check x <y then go on.More"],
  ["an unfinished image", "See ![chart](out/ch", "See"],
  ["an unfinished image in bold", "See **a ![chart](out/ch", "See a"],
])("previews %s", (_name, content, expected) => {
  const { container } = renderTimelineEntry(
    { ...visualMessage(content), transient: true }, { streaming: true },
  );
  expect([...container.querySelectorAll("p")].map(p => p.textContent?.trim()).join("")).toBe(expected);
  expect(container.querySelector("img")).toBeNull();
});

it.each([
  ["trailing", "Run:\n\n    foo(**kw"],
  ["after a heading", "# Run\n    foo(**kw"],
  ["before prose", "Run:\n\n    foo(**kw\n\nThen **stop"],
])("leaves indented code unchanged in previews: %s", (_name, content) => {
  const { container } = renderTimelineEntry(
    { ...visualMessage(content), transient: true }, { streaming: true },
  );
  expect(container.querySelector("[data-markdown-code-snippet] pre")?.textContent).toBe("foo(**kw");
});

it("previews incomplete formatting without leaking synthetic markup into the final answer", () => {
  const preview = (content: string) => ({ ...visualMessage(content), transient: true });
  const { container, rerender } = renderTimelineEntry(preview("See **results"), { streaming: true });
  expect(container.querySelector("strong")).toHaveTextContent("results");
  rerender(<TimelineEntry item={preview("See [results](https://exam")} streaming />);
  expect(container.querySelector("a")).toBeNull();
  expect(container.querySelector("p")).toHaveTextContent(/^See results$/);
  rerender(<TimelineEntry item={preview("~~~python\n**results")} streaming />);
  expect(container.querySelector("[data-code-block]")?.textContent).toBe("**results");
  rerender(<TimelineEntry item={visualMessage("See **results")} />);
  expect(screen.getByText("See **results")).toBeVisible();
});

it("does not animate catch-up snapshots, revisions or completed paragraphs", () => {
  const preview = (content: string) => ({ ...visualMessage(content), transient: true });
  const { container, rerender } = renderTimelineEntry(preview("Long answer. ".repeat(50)), { streaming: true });
  expect(container.querySelector(".stream-prose")).toBeNull();
  rerender(<TimelineEntry item={preview("Revised")} streaming />);
  expect(container.querySelector(".stream-prose")).toBeNull();
  rerender(<TimelineEntry item={preview("Revised\n\n- Latest update")} streaming />);
  expect(container.querySelector("p .stream-prose")).toBeNull();
  expect(container.querySelector("li .stream-prose")).toHaveTextContent("Latest");
});

it("bounds animation nodes without losing earlier text across many snapshots", () => {
  const preview = (content: string) => ({ ...visualMessage(content), transient: true });
  let content = "First";
  const { container, rerender } = renderTimelineEntry(preview(content), { streaming: true });
  for (let index = 0; index < 32; index++) {
    content += ` word${index}`;
    rerender(<TimelineEntry item={preview(content)} streaming />);
  }
  expect(container.querySelector("p")?.textContent).toBe(content);
  expect(container.querySelectorAll(".stream-prose")).toHaveLength(24);
  rerender(<TimelineEntry item={preview(content)} streaming={false} />);
  expect(container.querySelector(".stream-prose")).toBeNull();
  expect(container.querySelector("p")?.textContent).toBe(content);
});

it("keeps finished blocks mounted while later ones stream and the answer commits", () => {
  const preview = (content: string) => ({ ...visualMessage(content), transient: true });
  const start = "First **bold**\n\n```sh\nls\n```\n\nThen";
  const { container, rerender } = renderTimelineEntry(preview(start), { streaming: true });
  const nodes = [container.querySelector("p"), container.querySelector("[data-markdown-code-snippet]")];
  rerender(<TimelineEntry item={preview(`${start} **more`)} streaming />);
  expect([...container.querySelectorAll("strong")].map(node => node.textContent)).toEqual(["bold", "more"]);
  rerender(<TimelineEntry item={visualMessage(`${start} **more**\n\nEnd`)} />);
  expect([container.querySelector("p"), container.querySelector("[data-markdown-code-snippet]")]).toEqual(nodes);
  expect(container.querySelector("p")).toBe(nodes[0]);
});
