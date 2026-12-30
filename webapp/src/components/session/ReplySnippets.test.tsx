import userEvent from "@testing-library/user-event";
import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { createRef } from "react";
import { Composer, type ComposerHandle } from "./Composer";
import { ReplySelectionPopover, type ReplyPopoverHandle } from "./ReplySelectionPopover";
import { ReplySnippetCard } from "./ReplySnippetCard";
import { OpenWorkspaceFileLinkContext } from "./workspaceFileLinks";
import { renderWithProviders } from "../../test/render";

function selectText(node: Node, y = 200) {
  const range = document.createRange();
  range.selectNodeContents(node);
  range.getBoundingClientRect = () => new DOMRect(100, y, 80, 16);
  const selection = window.getSelection()!;
  selection.removeAllRanges();
  selection.addRange(range);
}

describe("reply to selection", () => {
  it("shows Reply for assistant selections and submits the comment", async () => {
    const user = userEvent.setup();
    const onAddReply = vi.fn();
    renderWithProviders(
      <>
        <div data-timeline-entry="assistant">
          <div data-timeline-content><p>Assistant answer</p></div>
        </div>
        <div data-timeline-entry="user">
          <div data-timeline-content><p>User text</p></div>
        </div>
        <ReplySelectionPopover onAddReply={onAddReply} />
      </>,
    );

    selectText(screen.getByText("User text"));
    fireEvent.mouseUp(document);
    await act(() => new Promise((resolve) => setTimeout(resolve, 0)));
    expect(screen.queryByRole("button", { name: "Reply" })).not.toBeInTheDocument();

    selectText(screen.getByText("Assistant answer"));
    fireEvent.mouseUp(document);
    await user.click(await screen.findByRole("button", { name: "Reply" }));
    const input = screen.getByRole("textbox", { name: "Reply comment" });
    await user.type(input, "Please explain{Enter}");
    expect(onAddReply).toHaveBeenCalledWith("Assistant answer", "Please explain", expect.any(Range));
    expect(screen.queryByRole("dialog", { name: "Reply to selection" })).not.toBeInTheDocument();
  });

  it("keeps the quoted text marked while the comment is typed", async () => {
    const highlights = new Map<string, unknown>();
    vi.stubGlobal("Highlight", class { ranges: Range[]; constructor(...ranges: Range[]) { this.ranges = ranges; } });
    vi.stubGlobal("CSS", { highlights });
    try {
      const user = userEvent.setup();
      renderWithProviders(
        <>
          <div data-timeline-entry="assistant">
            <div data-timeline-content><p>Assistant answer</p></div>
          </div>
          <ReplySelectionPopover onAddReply={vi.fn()} />
        </>,
      );
      selectText(screen.getByText("Assistant answer"));
      fireEvent.mouseUp(document);
      const reply = await screen.findByRole("button", { name: "Reply" });
      expect(highlights.size).toBe(0);
      await user.click(reply);
      const { ranges } = highlights.get("reply-quote") as { ranges: Range[] };
      expect(ranges.map(String)).toEqual(["Assistant answer"]);
      await user.keyboard("{Escape}");
      expect(highlights.size).toBe(0);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("marks only the selected occurrences until their replies are removed or sent", async () => {
    const highlights = new Map<string, { ranges: Range[] }>();
    vi.stubGlobal("Highlight", class { ranges: Range[]; constructor(...ranges: Range[]) { this.ranges = ranges; } });
    vi.stubGlobal("CSS", { highlights });
    try {
      const user = userEvent.setup();
      const ref = createRef<ComposerHandle>();
      renderWithProviders(
        <>
          <div data-timeline-entry="assistant">
            <div data-timeline-content><p>Same</p><p>Same</p></div>
          </div>
          <ReplySelectionPopover onAddReply={(...args) => ref.current!.addReplySnippet(...args)} />
          <Composer ref={ref} inputEnabled sessionEnded={false} liveSessionId="live-1"
            supportsImageInputs interactiveMode={false} isSubmitting={false} onSubmit={vi.fn().mockResolvedValue(undefined)} />
        </>,
      );
      const [first, second] = screen.getAllByText("Same");
      const marked = () => highlights.get("pending-replies")?.ranges.map(range => range.startContainer);
      selectText(second);
      fireEvent.mouseUp(document);
      await user.click(await screen.findByRole("button", { name: "Reply" }));
      await user.type(screen.getByRole("textbox", { name: "Reply comment" }), "Details{Enter}");
      expect(marked()).toEqual([second]);
      await user.keyboard("Thanks");
      expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue("Thanks");
      selectText(first);
      fireEvent.mouseUp(document);
      await user.click(await screen.findByRole("button", { name: "Explain" }));
      expect(marked()).toEqual([second, first]);
      await user.click(screen.getAllByRole("button", { name: "Remove reply snippet" })[0]);
      expect(marked()).toEqual([first]);
      await user.type(screen.getByRole("textbox"), "{Enter}");
      await waitFor(() => expect(highlights.size).toBe(0));
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("edits and deletes a pending comment only over marked lines", async () => {
    const user = userEvent.setup();
    const ref = createRef<ComposerHandle>();
    const highlights = new Map<string, unknown>();
    // Radix hides detached anchors in jsdom's zero-sized viewport.
    const width = vi.spyOn(document.documentElement, "clientWidth", "get").mockReturnValue(800);
    const height = vi.spyOn(document.documentElement, "clientHeight", "get").mockReturnValue(600);
    vi.stubGlobal("Highlight", class {});
    vi.stubGlobal("CSS", { ...CSS, highlights });
    try {
      renderWithProviders(
        <>
          <div data-timeline-entry="assistant">
            <div data-timeline-content><p>First line</p></div>
          </div>
          <Composer ref={ref} inputEnabled sessionEnded={false} liveSessionId="live-1"
            supportsImageInputs interactiveMode={false} isSubmitting={false} onSubmit={vi.fn()} />
        </>,
      );
      const answer = screen.getByText("First line");
      const range = document.createRange();
      range.selectNodeContents(answer);
      range.getBoundingClientRect = () => new DOMRect(10, 100, 200, 40);
      range.getClientRects = () => [new DOMRect(80, 100, 130, 20), new DOMRect(10, 120, 60, 20)] as unknown as DOMRectList;
      act(() => ref.current!.addReplySnippet("First line", "Original", range));
      const hover = () => fireEvent.mouseMove(answer, { clientX: 100, clientY: 110 });
      fireEvent.mouseMove(answer, { clientX: 20, clientY: 110 });
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
      hover();
      const input = await screen.findByDisplayValue("Original");
      await user.clear(input);
      await user.type(input, "Updated{Shift>}{Enter}{/Shift}line");
      expect(screen.queryByRole("button", { name: "Save changes" })).not.toBeInTheDocument();
      await user.keyboard("{Enter}");
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
      expect(screen.getByText("Updated line")).toBeInTheDocument();
      hover();
      const updated = await screen.findByRole("textbox", { name: "Reply comment" });
      await user.clear(updated);
      await user.type(updated, "Click away");
      await user.click(screen.getByRole("textbox", { name: "Message" }));
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
      expect(fireEvent.keyDown(screen.getByRole("textbox", { name: "Message" }), { key: "z", metaKey: true })).toBe(true);
      expect(screen.getByText("Click away")).toBeInTheDocument();
      hover();
      await user.type(await screen.findByDisplayValue("Click away"), " discarded{Escape}");
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
      hover();
      await user.type(await screen.findByDisplayValue("Click away"), " pending");
      await user.click(screen.getByRole("button", { name: "Delete" }));
      expect(screen.queryByTestId("reply-snippet-card")).not.toBeInTheDocument();
      expect(highlights.size).toBe(0);
    } finally {
      width.mockRestore();
      height.mockRestore();
      vi.unstubAllGlobals();
    }
  });

  it("points at the selection from above, or from below near the top edge", async () => {
    renderWithProviders(
      <>
        <div data-timeline-entry="assistant">
          <div data-timeline-content><p>Assistant answer</p></div>
        </div>
        <ReplySelectionPopover onAddReply={vi.fn()} />
      </>,
    );
    for (const [y, side] of [[200, "top"], [4, "bottom"]] as const) {
      selectText(screen.getByText("Assistant answer"), y);
      fireEvent.mouseUp(document);
      await waitFor(() => expect(document.querySelector("[data-reply-selection]")).toHaveAttribute("data-side", side));
    }
  });

  it.each(["Go ahead", "No go", "Explain"])("adds the selection with %s in one click", async (reply) => {
    const user = userEvent.setup();
    const ref = createRef<ComposerHandle>();
    const onAddReply = vi.fn((quote: string, comment: string, range?: Range) => {
      expect(window.getSelection()?.rangeCount).toBe(0);
      ref.current!.addReplySnippet(quote, comment, range);
    });
    renderWithProviders(
      <>
        <div data-timeline-entry="assistant">
          <div data-timeline-content><p>Want me to fix it?</p></div>
        </div>
        <ReplySelectionPopover onAddReply={onAddReply} />
        <Composer ref={ref} inputEnabled sessionEnded={false} liveSessionId="live-1"
          supportsImageInputs interactiveMode={false} isSubmitting={false} onSubmit={vi.fn()} />
      </>,
    );

    selectText(screen.getByText("Want me to fix it?"));
    fireEvent.mouseUp(document);
    await user.click(await screen.findByRole("button", { name: reply }));
    expect(onAddReply).toHaveBeenCalledExactlyOnceWith("Want me to fix it?", reply, expect.any(Range));
    expect(screen.queryByRole("group", { name: "Reply to selection" })).not.toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await user.keyboard("More details");
    expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue("More details");
  });

  it.each(["", "Please update it"])('focuses the composer after a workspace comment and sends with "%s"', async (note) => {
    const user = userEvent.setup();
    const ref = createRef<ComposerHandle>();
    const onSubmit = vi.fn<(payload: { text: string }) => Promise<void>>().mockResolvedValue(undefined);
    renderWithProviders(
      <>
        <div data-long-scroller="" tabIndex={0} data-testid="page">
          <div data-quote-path="src/app.ts">
            <div data-line="same" data-n="12"><span data-gutter="12" /><code>const answer = 42;</code></div>
          </div>
        </div>
        <ReplySelectionPopover onAddReply={(...args) => ref.current!.addReplySnippet(...args)} />
        <Composer ref={ref} inputEnabled sessionEnded={false} liveSessionId="live-1"
          supportsImageInputs interactiveMode={false} isSubmitting={false} onSubmit={onSubmit} />
      </>,
    );
    selectText(screen.getByText("const answer = 42;"));
    fireEvent.mouseUp(document);
    // Code is nothing to agree with, so there is no "Go ahead".
    const actions = await screen.findByRole("group", { name: "Reply to selection" });
    expect(actions).toHaveTextContent("CommentExplain");
    await user.click(screen.getByRole("button", { name: "Comment" }));
    expect(screen.getByRole("dialog")).toHaveTextContent("src/app.ts:12");
    await user.keyboard("Make it configurable{Enter}");
    expect(screen.getByRole("textbox", { name: "Message" })).toHaveFocus();
    expect(onSubmit).not.toHaveBeenCalled();
    await user.keyboard(`${note}{Enter}`);
    expect(onSubmit).toHaveBeenCalledOnce();
    const { text } = onSubmit.mock.calls[0][0];
    expect(text).toContain("src/app.ts:12\nconst answer = 42;");
    expect(text).toContain("Make it configurable");
    if (note) expect(text.endsWith(note)).toBe(true);
  });

  it.each(["{Escape}", "Comment{Enter}"])("returns focus to picked lines without a focusable composer after %s", async (keys) => {
    const user = userEvent.setup();
    const ref = createRef<ReplyPopoverHandle>();
    const onClose = vi.fn();
    renderWithProviders(
      <>
        <div tabIndex={0} data-testid="page"><span data-testid="line" /></div>
        <ReplySelectionPopover ref={ref} onAddReply={vi.fn()} />
      </>,
    );
    const line = screen.getByTestId("line");
    line.getBoundingClientRect = () => new DOMRect(40, 300, 20, 20);
    act(() => ref.current!.open("src/app.ts:3\ncode", screen.getByTestId("page"), { anchor: line, onClose }));
    expect(document.querySelector("[data-reply-selection]")).toHaveAttribute("data-side", "bottom");
    await user.keyboard(keys);
    expect(onClose).toHaveBeenCalledOnce();
    expect(screen.getByTestId("page")).toHaveFocus();
  });

  it("leads from a comment back to its lines", async () => {
    const open = vi.fn(() => true);
    renderWithProviders(
      <OpenWorkspaceFileLinkContext value={open}>
        <ReplySnippetCard quote={"src/my app.ts:3-5\nconst a = 1;"} comment="Rename this" />
      </OpenWorkspaceFileLinkContext>,
    );
    expect(screen.getByText("const a = 1;")).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: "src/my app.ts:3-5" }));
    expect(open).toHaveBeenCalledWith("src/my%20app.ts:3-5");
  });

  it("adds distinct replies without crypto.randomUUID on plain HTTP", () => {
    const ref = createRef<ComposerHandle>();
    renderWithProviders(
      <Composer ref={ref} inputEnabled sessionEnded={false} liveSessionId="live-1"
        supportsImageInputs interactiveMode={false} isSubmitting={false} onSubmit={vi.fn()} />,
    );
    vi.stubGlobal("crypto", {});
    try {
      act(() => {
        ref.current!.addReplySnippet("First", "One");
        ref.current!.addReplySnippet("Second", "Two");
      });
    } finally {
      vi.unstubAllGlobals();
    }
    const message = screen.getByRole("textbox", { name: "Message" });
    expect(message).toHaveFocus();
    expect(screen.getAllByTestId("reply-snippet-card")).toHaveLength(2);
    fireEvent.keyDown(message, { key: "Escape" });
    expect(screen.getByText("One")).toBeInTheDocument();
    expect(screen.queryByText("Two")).not.toBeInTheDocument();
  });

  it.each(["Control", "Meta"])("removes replies newest first with Escape and %s+Z", async (modifier) => {
    const user = userEvent.setup();
    const ref = createRef<ComposerHandle>();
    renderWithProviders(
      <Composer ref={ref} inputEnabled sessionEnded={false} liveSessionId="live-1"
        supportsImageInputs interactiveMode={false} isSubmitting={false} onSubmit={vi.fn()} />,
    );
    const message = screen.getByRole("textbox", { name: "Message" });
    await user.type(message, "Draft");
    act(() => {
      ref.current!.addReplySnippet("First quote", "Explain");
      ref.current!.addReplySnippet("src/app.ts:1\ncode", "Fix this");
    });
    await user.keyboard("{Escape}");
    expect(screen.queryByText("Fix this")).not.toBeInTheDocument();
    expect(screen.getByText("Explain")).toBeInTheDocument();
    await user.keyboard(`{${modifier}>}z{/${modifier}}`);
    expect(screen.queryByTestId("reply-snippet-card")).not.toBeInTheDocument();
    expect(message).toHaveFocus();
    expect(message).toHaveValue("Draft");
    act(() => ref.current!.addReplySnippet("Quote", "New comment"));
    await user.keyboard(" more");
    expect(fireEvent.keyDown(message, { key: "z", ctrlKey: true })).toBe(true);
    expect(screen.getByText("New comment")).toBeInTheDocument();
  });

  it("edits a draft comment inline without sending or changing the quote", async () => {
    const user = userEvent.setup();
    const ref = createRef<ComposerHandle>();
    const onSubmit = vi.fn<(payload: { text: string }) => Promise<void>>().mockResolvedValue(undefined);
    renderWithProviders(
      <Composer ref={ref} inputEnabled sessionEnded={false} liveSessionId="live-1"
        supportsImageInputs interactiveMode={false} isSubmitting={false} onSubmit={onSubmit} />,
    );
    act(() => ref.current!.addReplySnippet("Keep this quote", "Original"));
    const message = screen.getByRole("textbox", { name: "Message" });
    await user.click(screen.getByRole("button", { name: "Edit reply comment" }));
    expect(screen.getByDisplayValue("Original")).toHaveFocus();
    expect(screen.getByDisplayValue("Original")).toHaveClass("min-h-5", "p-0");
    await user.keyboard("discard{Escape}");
    expect(message).toHaveFocus();
    await user.click(screen.getByText("Original"));
    await user.clear(screen.getByRole("textbox", { name: "Reply comment" }));
    await user.keyboard("First{Shift>}{Enter}{/Shift}second{Enter}");
    expect(message).toHaveFocus();
    expect(onSubmit).not.toHaveBeenCalled();
    expect(fireEvent.keyDown(message, { key: "z", ctrlKey: true })).toBe(true);
    await user.click(screen.getByText("First second"));
    await user.keyboard("{Control>}a{/Control}Final version");
    await user.click(screen.getByRole("button", { name: "Send message" }));
    expect(onSubmit).toHaveBeenCalledTimes(1);
    const { text } = onSubmit.mock.calls[0][0];
    expect(text).toContain("<quoted_text>\nKeep this quote\n</quoted_text>");
    expect(text).toContain("<user_comment>\nFinal version\n</user_comment>");
  });

  it("sends reply snippets with xml tags alongside composer text", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn<(payload: { text: string; images: File[] }) => Promise<void>>()
      .mockResolvedValue(undefined);
    const ref = createRef<ComposerHandle>();
    renderWithProviders(
      <Composer
        ref={ref}
        inputEnabled
        sessionEnded={false}
        liveSessionId="live-1"
        supportsImageInputs
        interactiveMode={false}
        isSubmitting={false}
        onSubmit={onSubmit}
      />,
    );
    act(() => {
      ref.current!.addReplySnippet("first quote", "first comment");
      ref.current!.addReplySnippet("second quote", "second comment");
    });
    expect(screen.getAllByTestId("reply-snippet-card")).toHaveLength(2);
    await user.click(screen.getAllByRole("button", { name: "Remove reply snippet" })[1]);
    expect(screen.getAllByTestId("reply-snippet-card")).toHaveLength(1);

    await user.type(screen.getByRole("textbox"), "Overall note{Enter}");
    await waitFor(() => expect(onSubmit).toHaveBeenCalled());
    const text = onSubmit.mock.calls[0][0].text;
    expect(text).toContain("<quoted_text>\nfirst quote\n</quoted_text>");
    expect(text).toContain("<user_comment>\nfirst comment\n</user_comment>");
    expect(text).not.toContain("second quote");
    expect(text.endsWith("Overall note")).toBe(true);
    expect(screen.queryByTestId("reply-snippet-card")).not.toBeInTheDocument();
  });
});
