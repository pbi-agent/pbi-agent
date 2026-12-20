import {
  setupSessionTimeline,
  observeTranscriptResize,
  openWorking,
  renderLiveTools,
} from "./SessionTimeline.setup";
import userEvent from "@testing-library/user-event";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi, type MockInstance } from "vitest";
import { TooltipProvider } from "../ui/tooltip";
import { SessionTimeline } from "./SessionTimeline";
import type { TimelineItem } from "../../types";

describe("SessionTimeline", () => {
  setupSessionTimeline();

  it("resumes following updates after returning from an inspected media result", async ({ onTestFinished }) => {
    onTestFinished(() => { vi.unstubAllGlobals(); });
    const resize = observeTranscriptResize();
    vi.useFakeTimers();

    const firstItems = [
      {
        kind: "message" as const,
        itemId: "assistant-1",
        role: "assistant" as const,
        content: "I will inspect the file.",
        markdown: false,
      },
    ];

    const mediaItems = [
      ...firstItems,
      {
        kind: "tool_group" as const,
        itemId: "tool-1",
        label: "read_media",
        status: "completed" as const,
        items: [
          {
            text: "read_media TODO.md done",
            classes: "tool-call-read-media",
            metadata: {
              tool_name: "read_media" as const,
              path: "TODO.md",
              success: true,
              call_id: "call_media_scroll",
            },
          },
        ],
      },
    ];

    const { container, rerender } = render(
      <SessionTimeline
        items={firstItems}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    const scrollArea = container.querySelector<HTMLElement>("[data-session-scroll-area]");
    expect(scrollArea).not.toBeNull();
    Object.defineProperties(scrollArea, {
      clientHeight: { configurable: true, value: 400 },
      scrollHeight: { configurable: true, value: 1200 },
      scrollTop: { configurable: true, writable: true, value: 0 },
    });

    rerender(
      <SessionTimeline
        items={mediaItems}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={2}
      />,
    );

    openWorking();

    expect(screen.getAllByText("TODO.md")[0]).toBeInTheDocument();

    fireEvent.scroll(scrollArea!);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(150);
    });

    rerender(
      <SessionTimeline
        items={mediaItems}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Still working..." }}
        itemsVersion={3}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Latest activity" }));
    vi.mocked(HTMLElement.prototype).scrollTo.mockClear();
    await act(async () => {
      resize();
      await vi.advanceTimersByTimeAsync(32);
    });
    const scrollCalls = vi.mocked(HTMLElement.prototype).scrollTo.mock.calls;
    expect(scrollCalls.at(-1)?.[0]).toMatchObject({
      top: 800,
      behavior: "auto",
    });
    expect(screen.queryByText("New messages below")).not.toBeInTheDocument();
  });

  it("top-aligns newly sent text-only user messages", async () => {
    const { container, rerender } = render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "assistant-1",
            role: "assistant",
            content: "Ready.",
            markdown: false,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    const scrollArea = container.querySelector<HTMLElement>("[data-session-scroll-area]");
    expect(scrollArea).not.toBeNull();
    Object.defineProperties(scrollArea!, {
      clientHeight: { configurable: true, value: 400 },
      scrollHeight: { configurable: true, value: 1200 },
      scrollTop: { configurable: true, writable: true, value: 500 },
    });
    const scrollSpy = vi.spyOn(scrollArea!, "scrollTo");
    scrollSpy.mockClear();

    rerender(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "assistant-1",
            role: "assistant",
            content: "Ready.",
            markdown: false,
          },
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Do the task",
            markdown: false,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={2}
      />,
    );

    const userEntry = container.querySelector<HTMLElement>('[data-timeline-item-id="user-1"]');
    expect(userEntry).not.toBeNull();
    const anchor = userEntry!.closest<HTMLElement>('[data-scroll-anchor="true"]')!;
    expect(anchor).toHaveAttribute("data-message-id", "user-1");
    vi.spyOn(anchor, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 150, 320, 40));
    await waitFor(() => {
      expect(scrollSpy).toHaveBeenCalledWith({ top: 618, behavior: "auto" });
    });
    expect(container.querySelector("[data-message-scroller-spacer]")).not.toHaveAttribute("hidden");
  });

  it.each([
    { active: false, replace: false },
    { active: true, replace: false },
    { active: true, replace: true },
  ])("positions the newest prompt after pending activity ($active, replace: $replace)", async ({ active, replace }) => {
    const history: TimelineItem[] = [
      { kind: "message", role: "user", itemId: "first", content: "Earlier", markdown: false },
      { kind: "message", role: "assistant", itemId: "reply", content: "Earlier reply", markdown: false },
    ];
    const timeline = (items: TimelineItem[], pending: boolean) => (
      <SessionTimeline items={items} itemsVersion={items.at(-1)!.itemId} subAgents={{}}
        connection="connected" waitMessage={pending ? "Working" : null} processing={null} />
    );
    const { rerender } = render(timeline(history, true));
    const viewport = screen.getByRole("region", { name: "Messages" });
    Object.defineProperties(viewport, {
      clientHeight: { configurable: true, value: 400 },
      scrollHeight: { configurable: true, value: 1600 },
      scrollTop: { configurable: true, writable: true, value: 1000 },
    });
    const scroll = vi.spyOn(viewport, "scrollTo");
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
      if (this.dataset.messageId === "first") return new DOMRect(0, -1000, 320, 40);
      if (this.dataset.messageId === "latest") return new DOMRect(0, 320, 320, 40);
      return new DOMRect();
    });
    const retained = replace ? history.slice(0, 1) : history;
    rerender(timeline([...retained, {
      kind: "message", role: "user", itemId: "latest", content: "New question", markdown: false,
    }], active));
    if (active) {
      await waitFor(() => expect(scroll).toHaveBeenCalledWith({ top: 1200, behavior: "instant" }));
      expect(viewport.querySelector("[data-message-scroller-spacer]")).toHaveAttribute("hidden");
    } else {
      await waitFor(() => expect(scroll).toHaveBeenLastCalledWith({ top: 1288, behavior: "auto" }));
    }
  });

  it("releases a pending question once and stays unanchored through tool updates and completion", () => {
    const prompt: TimelineItem = { kind: "message", role: "user", itemId: "question", content: "Check", markdown: false };
    const view = (active: boolean, count: number) => (
      <SessionTimeline items={[prompt, ...Array.from({ length: count }, (_, i): TimelineItem => ({
        kind: "tool_group", itemId: `tool-${i}`, label: "shell", status: "completed", items: [{ text: "ok" }],
      }))]} itemsVersion={count} subAgents={{}} connection="connected" waitMessage={active ? "Working" : null} processing={null} />
    );
    const { rerender } = render(view(false, 0));
    const viewport = screen.getByRole("region", { name: "Messages" });
    Object.defineProperties(viewport, {
      clientHeight: { configurable: true, value: 400 },
      scrollHeight: { configurable: true, value: 1200 },
    });
    const scroll = vi.spyOn(viewport, "scrollTo");
    expect(viewport.querySelector('[data-scroll-anchor="true"]')).toBeInTheDocument();
    rerender(view(true, 0));
    expect(scroll).toHaveBeenCalledWith(expect.objectContaining({ behavior: "instant" }));
    scroll.mockClear();
    rerender(view(true, 6));
    fireEvent.click(screen.getByRole("button", { name: /Working/ }));
    // Absolute screen-reader labels must scroll inside the trace, not the transcript.
    expect(viewport.querySelector("[data-working-items]")).toHaveClass("relative");
    rerender(view(true, 7));
    rerender(view(false, 7));
    expect(viewport.querySelector('[data-scroll-anchor="true"]')).toBeNull();
    expect(scroll).not.toHaveBeenCalledWith(expect.objectContaining({ behavior: "instant" }));
  });

  it("opens hydrated history at the last question when its reply exceeds the viewport", async () => {
    const history: TimelineItem[] = [
      { kind: "message", role: "user", itemId: "first", content: "Earlier", markdown: false },
      { kind: "message", role: "user", itemId: "last", content: "Latest question", markdown: false },
      { kind: "message", role: "assistant", itemId: "reply", content: "Long reply", markdown: false },
    ];
    const timeline = (items: TimelineItem[]) => (
      <SessionTimeline items={items} itemsVersion={items.length} subAgents={{}}
        connection="connected" waitMessage={null} processing={null} />
    );
    const { rerender } = render(timeline([]));
    const viewport = screen.getByRole("region", { name: "Messages" });
    const scroll = vi.spyOn(viewport, "scrollTo");
    Object.defineProperties(viewport, {
      clientHeight: { configurable: true, value: 400 },
      scrollHeight: { configurable: true, value: 1600 },
    });
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
      if (this.dataset.messageId === "last") return new DOMRect(0, 600, 320, 40);
      if (this.dataset.messageId === "reply") return new DOMRect(0, 640, 320, 960);
      return new DOMRect();
    });
    rerender(timeline(history));
    await waitFor(() => expect(scroll).toHaveBeenLastCalledWith({ top: 568, behavior: "auto" }));
  });

  it("jumps to a selected message and resumes following from the menu", async () => {
    const user = userEvent.setup();
    const { container } = render(
      <SessionTimeline
        items={[
          { kind: "message", role: "user", itemId: "first", content: "Question", markdown: false },
          { kind: "message", role: "assistant", itemId: "reply", content: "Answer", markdown: false },
        ]}
        itemsVersion={1} subAgents={{}} connection="connected" waitMessage={null} processing={null}
      />,
    );
    const viewport = screen.getByRole("region", { name: "Messages" });
    const scroll = vi.spyOn(viewport, "scrollTo");
    Object.defineProperties(viewport, {
      clientHeight: { configurable: true, value: 400 },
      scrollHeight: { configurable: true, value: 1600 },
    });
    const reply = container.querySelector<HTMLElement>('[data-message-id="reply"]')!;
    vi.spyOn(reply, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 600, 320, 1000));
    const trigger = within(viewport.parentElement!).getByRole("button", { name: "Jump to message" });
    // Keep navigation stationary while the transcript scrolls.
    expect(viewport).not.toContainElement(trigger);
    await user.click(trigger);
    expect(screen.getByRole("menuitem", { name: "You: Question" })).toBeVisible();
    await user.click(screen.getByRole("menuitem", { name: "Assistant: Answer" }));
    expect(scroll).toHaveBeenLastCalledWith({ top: 600, behavior: "auto" });
    await user.click(trigger);
    await user.click(screen.getByRole("menuitem", { name: "Jump to latest" }));
    expect(scroll).toHaveBeenLastCalledWith({ top: 1200, behavior: "auto" });
  });

  it("shows the unread button only after a visible update while reading history", async () => {
    const timeline = (content: string) => (
      <SessionTimeline
        items={[{ kind: "message", role: "assistant", itemId: "reply", content, markdown: false }]}
        itemsVersion={content}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
      />
    );
    const { rerender } = render(timeline("First"));
    const viewport = screen.getByRole("region", { name: "Messages" });
    Object.defineProperties(viewport, {
      clientHeight: { configurable: true, value: 400 },
      scrollHeight: { configurable: true, value: 1000 },
    });
    const row = screen.getByRole("log").firstElementChild!;
    vi.spyOn(row, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 320, 1000));
    fireEvent.wheel(viewport, { deltaY: -100 });
    fireEvent.scroll(viewport);
    expect(screen.queryByText("New messages below")).not.toBeInTheDocument();
    const scroll = vi.spyOn(viewport, "scrollTo");
    scroll.mockClear();
    rerender(timeline("First and second"));
    const button = await screen.findByText("New messages below");
    expect(scroll).not.toHaveBeenCalled();
    fireEvent.click(button);
    expect(scroll).toHaveBeenCalledWith({ top: 600, behavior: "smooth" });
    await waitFor(() => expect(button).not.toBeInTheDocument());
  });

  it("keeps the bottom of newly sent image user messages visible without jumping upward", async () => {
    const originalImageComplete = Object.getOwnPropertyDescriptor(
      HTMLImageElement.prototype,
      "complete",
    );
    let rectSpy: MockInstance<HTMLElement["getBoundingClientRect"]> | undefined;
    Object.defineProperty(HTMLImageElement.prototype, "complete", {
      configurable: true,
      get: () => false,
    });

    const { container, rerender } = render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "assistant-1",
            role: "assistant",
            content: "Ready.",
            markdown: false,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
      { wrapper: TooltipProvider },
    );

    const scrollArea = container.querySelector<HTMLElement>("[data-session-scroll-area]");
    expect(scrollArea).not.toBeNull();
    Object.defineProperties(scrollArea!, {
      clientHeight: { configurable: true, value: 400 },
      scrollHeight: { configurable: true, value: 1400 },
      scrollTop: { configurable: true, writable: true, value: 600 },
    });
    const scrollSpy = vi.spyOn(scrollArea!, "scrollTo");
    scrollSpy.mockClear();

    try {
      rerender(
        <SessionTimeline
          items={[
            {
              kind: "message",
              itemId: "assistant-1",
              role: "assistant",
              content: "Ready.",
              markdown: false,
            },
            {
              kind: "message",
              itemId: "user-1",
              role: "user",
              content: "Describe this image",
              markdown: false,
              imageAttachments: [
                {
                  upload_id: "upload-1",
                  name: "tall.png",
                  mime_type: "image/png",
                  byte_count: 1234,
                  preview_url: "/uploads/upload-1/preview",
                },
              ],
            },
          ]}
          subAgents={{}}
          connection="connected"
          waitMessage={null}
          processing={null}
          itemsVersion={2}
        />,
      );

      const userEntry = container.querySelector<HTMLElement>('[data-timeline-item-id="user-1"]');
      const image = screen.getByRole("img", { name: "tall.png" });
      expect(userEntry).not.toBeNull();
      Object.defineProperty(userEntry!, "offsetTop", {
        configurable: true,
        value: 200,
      });
      rectSpy = vi.spyOn(HTMLElement.prototype, "getBoundingClientRect");
      rectSpy.mockImplementation(function getMockRect(this: HTMLElement) {
        if (this === scrollArea) {
          return {
            x: 0,
            y: 0,
            top: 0,
            right: 400,
            bottom: 400,
            left: 0,
            width: 400,
            height: 400,
            toJSON: () => ({}),
          };
        }
        if (this === userEntry) {
          return {
            x: 0,
            y: 0,
            top: 0,
            right: 400,
            bottom: 700,
            left: 0,
            width: 400,
            height: 700,
            toJSON: () => ({}),
          };
        }
        return {
          x: 0,
          y: 0,
          top: 0,
          right: 0,
          bottom: 0,
          left: 0,
          width: 0,
          height: 0,
          toJSON: () => ({}),
        };
      });

      fireEvent.load(image);

      await waitFor(() => {
        expect(scrollSpy).toHaveBeenCalledWith({
          top: 900,
          behavior: "instant",
        });
      });
      expect(scrollSpy).not.toHaveBeenCalledWith({
        top: 192,
        behavior: "instant",
      });
    } finally {
      rectSpy?.mockRestore();
      if (originalImageComplete) {
        Object.defineProperty(HTMLImageElement.prototype, "complete", originalImageComplete);
      } else {
        delete (HTMLImageElement.prototype as { complete?: boolean }).complete;
      }
    }
  });

  it("bottom-aligns image user messages that update an existing latest user item", async () => {
    const originalImageComplete = Object.getOwnPropertyDescriptor(
      HTMLImageElement.prototype,
      "complete",
    );
    let rectSpy: MockInstance<HTMLElement["getBoundingClientRect"]> | undefined;
    Object.defineProperty(HTMLImageElement.prototype, "complete", {
      configurable: true,
      get: () => false,
    });

    const { container, rerender } = render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "assistant-1",
            role: "assistant",
            content: "Ready.",
            markdown: false,
          },
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Describe this image",
            markdown: false,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
      { wrapper: TooltipProvider },
    );

    const scrollArea = container.querySelector<HTMLElement>("[data-session-scroll-area]");
    expect(scrollArea).not.toBeNull();
    Object.defineProperties(scrollArea!, {
      clientHeight: { configurable: true, value: 400 },
      scrollHeight: { configurable: true, value: 1400 },
      scrollTop: { configurable: true, writable: true, value: 100 },
    });
    const scrollSpy = vi.spyOn(scrollArea!, "scrollTo");
    scrollSpy.mockClear();

    try {
      fireEvent.scroll(scrollArea!);

      rerender(
        <SessionTimeline
          items={[
            {
              kind: "message",
              itemId: "assistant-1",
              role: "assistant",
              content: "Ready.",
              markdown: false,
            },
            {
              kind: "message",
              itemId: "user-1",
              role: "user",
              content: "Describe this image",
              markdown: false,
              imageAttachments: [
                {
                  upload_id: "upload-1",
                  name: "tall.png",
                  mime_type: "image/png",
                  byte_count: 1234,
                  preview_url: "/uploads/upload-1/preview",
                },
              ],
            },
          ]}
          subAgents={{}}
          connection="connected"
          waitMessage={null}
          processing={null}
          itemsVersion={2}
        />,
      );

      const userEntry = container.querySelector<HTMLElement>('[data-timeline-item-id="user-1"]');
      const image = screen.getByRole("img", { name: "tall.png" });
      expect(userEntry).not.toBeNull();
      rectSpy = vi.spyOn(HTMLElement.prototype, "getBoundingClientRect");
      rectSpy.mockImplementation(function getMockRect(this: HTMLElement) {
        if (this === scrollArea) {
          return {
            x: 0,
            y: 0,
            top: 0,
            right: 400,
            bottom: 400,
            left: 0,
            width: 400,
            height: 400,
            toJSON: () => ({}),
          };
        }
        if (this === userEntry) {
          return {
            x: 0,
            y: 0,
            top: 0,
            right: 400,
            bottom: 700,
            left: 0,
            width: 400,
            height: 700,
            toJSON: () => ({}),
          };
        }
        return {
          x: 0,
          y: 0,
          top: 0,
          right: 0,
          bottom: 0,
          left: 0,
          width: 0,
          height: 0,
          toJSON: () => ({}),
        };
      });

      fireEvent.load(image);

      await waitFor(() => {
        expect(scrollSpy).toHaveBeenCalledWith({
          top: 400,
          behavior: "instant",
        });
      });
      expect(screen.queryByText("New messages below")).not.toBeInTheDocument();
    } finally {
      rectSpy?.mockRestore();
      if (originalImageComplete) {
        Object.defineProperty(HTMLImageElement.prototype, "complete", originalImageComplete);
      } else {
        delete (HTMLImageElement.prototype as { complete?: boolean }).complete;
      }
    }
  });

  it("color-codes the active Working header for tool_execution phase", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "tool_group",
            itemId: "tool-1",
            label: "shell",
            status: "running",
            items: [{ text: "ls" }],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Running shell..." }}
        itemsVersion={1}
      />,
    );

    const trigger = screen.getByRole("button", { name: /Working/ });
    expect(trigger).toHaveAttribute("data-phase", "tool_execution");
    const shimmer = trigger.querySelector('[data-component="text-shimmer"]');
    expect(shimmer).toHaveAttribute("data-active", "true");
    expect(shimmer?.querySelector('[data-slot="text-shimmer-char-shimmer"]')).toHaveAttribute("data-run", "true");
    expect(screen.queryByLabelText("running")).not.toBeInTheDocument();
  });

  it("color-codes the active Working header for model_wait phase", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "thinking",
            itemId: "thinking-1",
            title: "Thinking",
            content: "Planning",
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "model_wait", message: "Analyzing..." }}
        itemsVersion={1}
      />,
    );

    const trigger = screen.getByRole("button", { name: /Working/ });
    expect(trigger).toHaveAttribute("data-phase", "model_wait");
    const shimmer = trigger.querySelector('[data-component="text-shimmer"]');
    expect(shimmer).toHaveAttribute("data-active", "true");
    expect(shimmer?.querySelector('[data-slot="text-shimmer-char-shimmer"]')).toHaveAttribute("data-run", "true");
    expect(screen.queryByLabelText("running")).not.toBeInTheDocument();
  });

  it("delays active Working phase color changes without replacing the shimmer label", () => {
    vi.useFakeTimers();
    const items = [
      {
        kind: "thinking" as const,
        itemId: "thinking-1",
        title: "Thinking",
        content: "Planning",
      },
    ];
    const { rerender } = render(
      <SessionTimeline
        items={items}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "model_wait", message: "Analyzing..." }}
        itemsVersion={1}
      />,
    );

    const trigger = screen.getByRole("button", { name: /Working/ });
    const shimmer = trigger.querySelector('[data-component="text-shimmer"]');
    expect(shimmer).toHaveAttribute("data-active", "true");
    expect(trigger).toHaveAttribute("data-phase", "model_wait");

    rerender(
      <SessionTimeline
        items={items}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Running shell..." }}
        itemsVersion={2}
      />,
    );

    expect(trigger).toHaveAttribute("data-phase", "model_wait");
    expect(trigger.querySelector('[data-component="text-shimmer"]')).toBe(shimmer);
    expect(screen.queryByLabelText("running")).not.toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(900);
    });

    expect(trigger).toHaveAttribute("data-phase", "tool_execution");
    expect(trigger.querySelector('[data-component="text-shimmer"]')).toBe(shimmer);
  });

  it("keeps the active Working shimmer stable and delays color changes when the first tool run replaces the placeholder", () => {
    vi.useFakeTimers();
    const initialItems = [
      {
        kind: "message" as const,
        itemId: "user-1",
        role: "user" as const,
        content: "Do the task",
        markdown: false,
      },
    ];
    const toolItems = [
      ...initialItems,
      {
        kind: "tool_group" as const,
        itemId: "tool-1",
        label: "shell",
        status: "running" as const,
        items: [
          {
            text: "Running command",
            metadata: {
              tool_name: "shell" as const,
              command: "echo ok",
            },
          },
        ],
      },
    ];
    const { rerender } = render(
      <SessionTimeline
        items={initialItems}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "model_wait", message: "Analyzing..." }}
        itemsVersion={1}
      />,
    );

    const trigger = screen.getByRole("button", { name: /Working/ });
    const shimmer = trigger.querySelector('[data-component="text-shimmer"]');
    expect(shimmer).toHaveAttribute("data-active", "true");
    expect(trigger).toHaveAttribute("data-phase", "model_wait");

    rerender(
      <SessionTimeline
        items={toolItems}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Running shell..." }}
        itemsVersion={2}
      />,
    );

    expect(trigger).toHaveAttribute("data-phase", "model_wait");
    expect(trigger.querySelector('[data-component="text-shimmer"]')).toBe(shimmer);
    expect(screen.queryByLabelText("running")).not.toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(900);
    });

    expect(trigger).toHaveAttribute("data-phase", "tool_execution");
    expect(trigger.querySelector('[data-component="text-shimmer"]')).toBe(shimmer);
  });

  it("clears stale queued active Working phases when the current phase returns to the visible color", () => {
    vi.useFakeTimers();
    const items = [
      {
        kind: "thinking" as const,
        itemId: "thinking-1",
        title: "Thinking",
        content: "Planning",
      },
    ];
    const { rerender } = render(
      <SessionTimeline
        items={items}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "model_wait", message: "Analyzing..." }}
        itemsVersion={1}
      />,
    );

    const trigger = screen.getByRole("button", { name: /Working/ });
    expect(trigger).toHaveAttribute("data-phase", "model_wait");

    rerender(
      <SessionTimeline
        items={items}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Running shell..." }}
        itemsVersion={2}
      />,
    );
    rerender(
      <SessionTimeline
        items={items}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "model_wait", message: "Analyzing..." }}
        itemsVersion={3}
      />,
    );

    expect(trigger).toHaveAttribute("data-phase", "model_wait");

    act(() => {
      vi.advanceTimersByTime(900);
    });

    expect(trigger).toHaveAttribute("data-phase", "model_wait");
  });

  it("shows each queued active Working phase for a visible interval", () => {
    vi.useFakeTimers();
    const items = [
      {
        kind: "thinking" as const,
        itemId: "thinking-1",
        title: "Thinking",
        content: "Planning",
      },
    ];
    const { rerender } = render(
      <SessionTimeline
        items={items}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "model_wait", message: "Analyzing..." }}
        itemsVersion={1}
      />,
    );

    const trigger = screen.getByRole("button", { name: /Working/ });
    expect(trigger).toHaveAttribute("data-phase", "model_wait");

    rerender(
      <SessionTimeline
        items={items}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Running shell..." }}
        itemsVersion={2}
      />,
    );
    rerender(
      <SessionTimeline
        items={items}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "finalizing", message: "Finalizing..." }}
        itemsVersion={3}
      />,
    );

    expect(trigger).toHaveAttribute("data-phase", "model_wait");

    act(() => {
      vi.advanceTimersByTime(900);
    });

    expect(trigger).toHaveAttribute("data-phase", "tool_execution");

    act(() => {
      vi.advanceTimersByTime(899);
    });

    expect(trigger).toHaveAttribute("data-phase", "tool_execution");

    act(() => {
      vi.advanceTimersByTime(1);
    });

    expect(trigger).toHaveAttribute("data-phase", "finalizing");
  });

  it("renders a synthetic Working header when the latest item is a user message and the session is active", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Do the task",
            markdown: false,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "starting", message: "Starting..." }}
        itemsVersion={1}
      />,
    );

    const trigger = screen.getByRole("button", { name: /Working/ });
    expect(trigger).toHaveAttribute("data-phase", "starting");
    expect(trigger.querySelector('[data-component="text-shimmer"]')).toHaveAttribute("data-active", "true");
    expect(screen.queryByLabelText("running")).not.toBeInTheDocument();
    // Clicking the synthetic header must not crash even with no body content.
    fireEvent.click(trigger);
    expect(screen.getByRole("button", { name: /Working/ })).toBeInTheDocument();
  });

  it("falls back to data-phase=active when waitMessage is set without processing", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Do the task",
            markdown: false,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage="Waiting for tool..."
        processing={null}
        itemsVersion={1}
      />,
    );

    const trigger = screen.getByRole("button", { name: /Working/ });
    expect(trigger).toHaveAttribute("data-phase", "active");
    expect(trigger.querySelector('[data-component="text-shimmer"]')).toHaveAttribute("data-active", "true");
    expect(screen.queryByLabelText("running")).not.toBeInTheDocument();
  });

  it("does not render the legacy bottom processing indicator", () => {
    const { container } = render(
      <SessionTimeline
        items={[
          {
            kind: "thinking",
            itemId: "thinking-1",
            title: "Thinking",
            content: "Planning",
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "model_wait", message: "Analyzing..." }}
        itemsVersion={1}
      />,
    );

    expect(container.querySelector(".processing-indicator")).toBeNull();
    expect(screen.queryByText("Analyzing...")).not.toBeInTheDocument();
  });

  it("keeps Working details collapsed by default while a tool is running", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Run it",
            markdown: false,
          },
          {
            kind: "tool_group" as const,
            itemId: "tool-1",
            label: "shell",
            status: "running" as const,
            items: [
              {
                text: "ls -la",
                metadata: {
                  tool_name: "shell",
                  status: "running" as const,
                  command: "ls -la",
                },
              },
            ],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Running shell..." }}
        itemsVersion={1}
      />,
    );

    const workingButton = screen.getByRole("button", { name: /Working/ });
    expect(workingButton).toHaveAttribute("aria-expanded", "false");
    // The inner shell command text should not be in the DOM yet because the
    // collapsible defaults to closed for running tools.
    expect(screen.queryByText("ls -la", { selector: ":not([data-working-intent-label])" })).not.toBeInTheDocument();
  });

  it("does not repeatedly align an opened Working block after the reader scrolls away", async () => {
    vi.useFakeTimers();
    const { viewport, append } = renderLiveTools();
    Object.defineProperties(viewport, { clientHeight: { value: 400 }, scrollHeight: { value: 1000 } });
    viewport.scrollTop = 600;
    fireEvent.scroll(viewport);
    viewport.scrollTop = 200;
    fireEvent.scroll(viewport);
    const scroll = vi.spyOn(viewport, "scrollTo");
    scroll.mockClear();
    append(12);
    await act(async () => { await vi.advanceTimersByTimeAsync(500); });
    expect(scroll).not.toHaveBeenCalled();
    expect(viewport.scrollTop).toBe(200);
    vi.useRealTimers();
  });

  it("does not jump the viewport when the user opens a completed historical Working block", async () => {
    const items = [
      {
        kind: "message" as const,
        itemId: "user-1",
        role: "user" as const,
        content: "Run a task",
        markdown: false,
      },
      {
        kind: "tool_group" as const,
        itemId: "tool-1",
        label: "shell",
        // No `status` field => completed historical tool group.
        items: [
          {
            text: "ls -la\nfile-a\nfile-b",
            metadata: {
              tool_name: "shell",
              command: "ls -la",
            },
          },
        ],
      },
      {
        kind: "message" as const,
        itemId: "assistant-1",
        role: "assistant" as const,
        content: "All done.",
        markdown: true,
      },
    ];

    const { container } = render(
      <SessionTimeline
        items={items}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        // Session is no longer active — the assistant final message has
        // arrived. The Working block is purely historical.
        processing={null}
        itemsVersion={1}
      />,
    );

    const scrollArea = container.querySelector<HTMLElement>("[data-session-scroll-area]");
    expect(scrollArea).not.toBeNull();
    Object.defineProperties(scrollArea!, {
      clientHeight: { configurable: true, value: 400 },
      scrollHeight: { configurable: true, value: 2000 },
      scrollTop: { configurable: true, writable: true, value: 600 },
    });

    const scrollSpy = vi.spyOn(scrollArea!, "scrollTo");
    // Drop any scrollTo calls triggered by the initial mount/new-item
    // effect — we only care about what happens when the user opens the
    // historical block.
    scrollSpy.mockClear();

    fireEvent.click(screen.getByRole("button", { name: /Intermediate results/ }));
    scrollSpy.mockClear();

    const workingButton = screen.getByRole("button", { name: /Working/ });
    // The closeSignal forces historical Working blocks closed once the
    // final assistant message arrives.
    expect(workingButton).toHaveAttribute("aria-expanded", "false");

    await act(async () => {
      fireEvent.click(workingButton);
      // Flush the requestAnimationFrame the user-open handler would have
      // scheduled if it were (incorrectly) wired for this WorkRun.
      await new Promise((resolve) => requestAnimationFrame(() => resolve(null)));
    });

    expect(workingButton).toHaveAttribute("aria-expanded", "true");
    // The historical block should expand silently — no programmatic scroll,
    // because that callback is reserved for the active running run.
    expect(scrollSpy).not.toHaveBeenCalled();
    // And the inner Collapsible content has actually mounted (i.e. the
    // expand worked even though we didn't run the user-open scroll path).
    expect(
      container.querySelector("[data-work-run-body]"),
    ).not.toBeNull();
  });

  it("keeps a completed read_media Working block collapsed unless the user opened it", () => {
    const userMessage = {
      kind: "message" as const,
      itemId: "user-1",
      role: "user" as const,
      content: "Inspect the file",
      markdown: false,
    };
    const mediaEntry = {
      text: "read_media TODO.md",
      classes: "tool-call-read-media",
      metadata: {
        tool_name: "read_media" as const,
        path: "TODO.md",
        call_id: "call_media_running",
      },
    };
    const runningTool = {
      kind: "tool_group" as const,
      itemId: "tool-1",
      label: "read_media",
      status: "running" as const,
      items: [mediaEntry],
    };
    const runningItems = [userMessage, runningTool];

    const { rerender } = render(
      <SessionTimeline
        items={runningItems}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Applying..." }}
        itemsVersion={1}
      />,
    );

    // While running, the panel is collapsed.
    let workingButton = screen.getByRole("button", { name: /Working/ });
    expect(workingButton).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("TODO.md")).not.toBeInTheDocument();

    const completedItems = [
      userMessage,
      {
        ...runningTool,
        status: undefined,
        items: [
          {
            ...mediaEntry,
            metadata: {
              ...mediaEntry.metadata,
              success: true,
            },
          },
        ],
      },
    ];

    rerender(
      <SessionTimeline
        items={completedItems}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={2}
      />,
    );

    // Once the run completes, the media result stays collapsed until the
    // user opens this specific block.
    fireEvent.click(screen.getByRole("button", { name: /Intermediate results/ }));
    workingButton = screen.getByRole("button", { name: /Working/ });
    expect(workingButton).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("TODO.md")).not.toBeInTheDocument();

    workingButton = openWorking();

    expect(workingButton).toHaveAttribute("aria-expanded", "true");
    expect(screen.getAllByText("TODO.md")[0]).toBeInTheDocument();
  });

  it(
    "keeps the read_media Working block collapsed when tool completion and"
      + " the final assistant message arrive in the same update",
    async () => {
      const userMessage = {
        kind: "message" as const,
        itemId: "user-1",
        role: "user" as const,
        content: "Inspect the file",
        markdown: false,
      };
      const mediaEntry = {
        text: "read_media TODO.md",
        classes: "tool-call-read-media",
        metadata: {
          tool_name: "read_media" as const,
          path: "TODO.md",
          call_id: "call_media_race",
        },
      };
      const runningTool = {
        kind: "tool_group" as const,
        itemId: "tool-1",
        label: "read_media",
        status: "running" as const,
        items: [mediaEntry],
      };

      const { rerender } = render(
        <SessionTimeline
          items={[userMessage, runningTool]}
          subAgents={{}}
          connection="connected"
          waitMessage={null}
          processing={{
            active: true,
            phase: "tool_execution",
            message: "Applying...",
          }}
          itemsVersion={1}
        />,
      );

      // While the tool is running the panel is collapsed.
      let workingButton = screen.getByRole("button", { name: /Working/ });
      expect(workingButton).toHaveAttribute("aria-expanded", "false");
      expect(screen.queryByText("TODO.md")).not.toBeInTheDocument();

      // Single render where the tool flips running -> completed AND the final
      // assistant response is appended. Completed read_media blocks must not
      // auto-open.
      const completedTool = {
        ...runningTool,
        status: undefined,
        items: [
          {
            ...mediaEntry,
            metadata: {
              ...mediaEntry.metadata,
              success: true,
            },
          },
        ],
      };
      rerender(
        <SessionTimeline
          items={[
            userMessage,
            completedTool,
            {
              kind: "message",
              itemId: "assistant-1",
              role: "assistant",
              content: "Done.",
              markdown: true,
            },
          ]}
          subAgents={{}}
          connection="connected"
          waitMessage={null}
          processing={null}
          itemsVersion={2}
        />,
      );

      await waitFor(() => {
        expect(screen.getByRole("button", { name: /Intermediate results/ })).toBeInTheDocument();
      });
      fireEvent.click(screen.getByRole("button", { name: /Intermediate results/ }));
      workingButton = screen.getByRole("button", { name: /Working/ });
      expect(workingButton).toHaveAttribute("aria-expanded", "false");
      expect(screen.queryByText("TODO.md")).not.toBeInTheDocument();
    },
  );

  it("closes other Working blocks when one is expanded", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Do the work",
            markdown: false,
          },
          {
            kind: "tool_group",
            itemId: "tool-1",
            label: "shell",
            status: "completed",
            items: [{ text: "first output" }],
          },
          {
            kind: "message",
            itemId: "assistant-1",
            role: "assistant",
            content: "Continuing.",
            markdown: true,
          },
          {
            kind: "tool_group",
            itemId: "tool-2",
            label: "read_media",
            status: "completed",
            items: [{ text: "second output" }],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Intermediate results/ }));

    let workingButtons = screen.getAllByRole("button", { name: /Working/ });
    expect(workingButtons).toHaveLength(2);

    fireEvent.click(workingButtons[0]);
    expect(workingButtons[0]).toHaveAttribute("aria-expanded", "true");
    expect(workingButtons[1]).toHaveAttribute("aria-expanded", "false");

    fireEvent.click(workingButtons[1]);

    workingButtons = screen.getAllByRole("button", { name: /Working/ });
    expect(workingButtons[0]).toHaveAttribute("aria-expanded", "false");
    expect(workingButtons[1]).toHaveAttribute("aria-expanded", "true");
  });

  it("keeps the next Working block collapsed after an intermediate assistant message", () => {
    const firstTool = {
      kind: "tool_group" as const,
      itemId: "tool-1",
      label: "shell",
      status: undefined,
      items: [{ text: "first output" }],
    };
    const secondTool = {
      kind: "tool_group" as const,
      itemId: "tool-2",
      label: "read_media",
      status: "running" as const,
      items: [
        {
          text: "read_media NEXT.md",
          classes: "tool-call-read-media",
          metadata: {
            tool_name: "read_media" as const,
            path: "NEXT.md",
            call_id: "call_media_next",
          },
        },
      ],
    };

    const { rerender } = render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Do the work",
            markdown: false,
          },
          firstTool,
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Running..." }}
        itemsVersion={1}
      />,
    );

    const firstWorkingButton = openWorking();
    expect(firstWorkingButton).toHaveAttribute("aria-expanded", "true");
expect(screen.getAllByText("first output")[0]).toBeInTheDocument();

    rerender(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Do the work",
            markdown: false,
          },
          firstTool,
          {
            kind: "message",
            itemId: "assistant-1",
            role: "assistant",
            content: "I found something; continuing.",
            markdown: true,
          },
          secondTool,
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Running..." }}
        itemsVersion={2}
      />,
    );

    const workingButtons = screen.getAllByRole("button", { name: /Working/ });
    expect(workingButtons).toHaveLength(2);
    expect(workingButtons[0]).toHaveAttribute("aria-expanded", "true");
    expect(workingButtons[1]).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("NEXT.md")).not.toBeInTheDocument();
  });
});
