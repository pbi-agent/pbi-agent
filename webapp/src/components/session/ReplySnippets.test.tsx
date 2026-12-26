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
    expect(onAddReply).toHaveBeenCalledWith("Assistant answer", "Please explain");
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
    const onAddReply = vi.fn();
    renderWithProviders(
      <>
        <div data-timeline-entry="assistant">
          <div data-timeline-content><p>Want me to fix it?</p></div>
        </div>
        <ReplySelectionPopover onAddReply={onAddReply} />
      </>,
    );

    selectText(screen.getByText("Want me to fix it?"));
    fireEvent.mouseUp(document);
    await user.click(await screen.findByRole("button", { name: reply }));
    expect(onAddReply).toHaveBeenCalledExactlyOnceWith("Want me to fix it?", reply);
    expect(screen.queryByRole("group", { name: "Reply to selection" })).not.toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(window.getSelection()?.rangeCount).toBe(0);
  });

  it("comments on code from the workspace panel and stays there afterwards", async () => {
    const user = userEvent.setup();
    const onAddReply = vi.fn();
    renderWithProviders(
      <>
        <div data-long-scroller="" tabIndex={0} data-testid="page">
          <div data-quote-path="src/app.ts">
            <div data-line="same" data-n="12"><span data-gutter="12" /><code>const answer = 42;</code></div>
          </div>
        </div>
        <ReplySelectionPopover onAddReply={onAddReply} />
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
    expect(onAddReply).toHaveBeenCalledExactlyOnceWith("src/app.ts:12\nconst answer = 42;", "Make it configurable");
    expect(screen.getByTestId("page")).toHaveFocus();
  });

  it("opens below picked lines and lets go of them on Escape", async () => {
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
    await user.keyboard("{Escape}");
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
