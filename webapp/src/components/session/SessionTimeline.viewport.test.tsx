import {
  observeTranscriptResize,
  prompt,
  render,
  reply,
  setupSessionTimeline,
  shell,
  stepTriggers,
  timeline,
  toggleSteps,
} from "./SessionTimeline.setup";
import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi, type MockInstance } from "vitest";
import { SessionTimeline } from "./SessionTimeline";
import type { TimelineItem } from "../../types";

describe("SessionTimeline", () => {
  setupSessionTimeline();

  it("jumps to the matching answer after history loads, not the last identical answer", async () => {
    const anchor = { targetRunId: "run-a" };
    const { container, rerender } = render(timeline([], anchor));
    const viewport = container.querySelector<HTMLElement>("[data-session-scroll-area]")!;
    Object.defineProperties(viewport, {
      clientHeight: { configurable: true, value: 400 },
      scrollHeight: { configurable: true, value: 1600 },
    });
    const jump = vi.spyOn(viewport, "scrollTo");
    const items = [
      prompt("First"), reply("Done", { itemId: "msg-2", turnRunId: "run-a" }),
      prompt("Second"), reply("Done", { itemId: "msg-4", turnRunId: "run-b" }),
    ];
    rerender(timeline(items, anchor));
    const target = container.querySelector<HTMLElement>('[data-timeline-item-id="msg-2"]')!;
    vi.spyOn(target, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 620, 300, 50));
    await waitFor(() => expect(target).toHaveAttribute("data-run-target"));
    expect(container.querySelectorAll("[data-run-target]")).toHaveLength(1);
    expect(jump).toHaveBeenCalledWith(expect.objectContaining({ top: 572 }));
    expect(target.querySelector("a")).toHaveAttribute("href", "/dashboard/runs/run-a");
  });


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

    toggleSteps();
    fireEvent.click(stepTriggers()[0]);
    expect(stepTriggers()[0]).toHaveAttribute("aria-expanded", "true");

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
      if (this.dataset.messageId === "last") return new DOMRect(0, 600, 320, 1000);
      return new DOMRect();
    });
    rerender(timeline(history));
    await waitFor(() => expect(scroll).toHaveBeenLastCalledWith({ top: 568, behavior: "auto" }));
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

  it("does not jump when the reader opens the steps of a finished turn", async () => {
    render(timeline([prompt("Run a task"), shell("ls", { result: { stdout: "file-a" } }), reply("All done.")]));
    const viewport = screen.getByRole("region", { name: "Messages" });
    Object.defineProperties(viewport, {
      clientHeight: { configurable: true, value: 400 },
      scrollHeight: { configurable: true, value: 2000 },
      scrollTop: { configurable: true, writable: true, value: 600 },
    });
    const scroll = vi.spyOn(viewport, "scrollTo");
    scroll.mockClear();
    toggleSteps();
    fireEvent.click(stepTriggers()[0]);
    // Nothing may be scheduled for the next frame either.
    await act(() => new Promise((resolve) => requestAnimationFrame(() => resolve(null))));
    expect(screen.getByText("file-a")).toBeInTheDocument();
    expect(scroll).not.toHaveBeenCalled();
  });

  it("follows the bottom when a tool group appends to a running turn", async ({ onTestFinished }) => {
    onTestFinished(() => { vi.unstubAllGlobals(); });
    const resize = observeTranscriptResize();
    const scrollTo = vi.fn();
    HTMLElement.prototype.scrollTo = scrollTo;
    const { container, rerender } = render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "sub-user-1",
            role: "user",
            content: "Implement the task",
            markdown: false,
            subAgentId: "subagent-1",
          },
          {
            kind: "message",
            itemId: "subagent-1-progress",
            role: "assistant",
            content: "Continuing.",
            markdown: true,
            subAgentId: "subagent-1",
          },
          {
            kind: "tool_group",
            itemId: "subagent-1-tool-1",
            label: "shell",
            status: "completed",
            subAgentId: "subagent-1",
            items: [
              {
                text: "first command",
                metadata: { tool_name: "shell", status: "completed" },
              },
            ],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "model_wait", message: "Waiting" }}
        itemsVersion={1}
        showSubAgentCards={false}
      />,
    );

    const scrollArea = container.querySelector<HTMLElement>("[data-session-scroll-area]");
    expect(scrollArea).not.toBeNull();
    Object.defineProperty(scrollArea!, "scrollHeight", { configurable: true, value: 2000 });
    scrollTo.mockClear();

    rerender(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "sub-user-1",
            role: "user",
            content: "Implement the task",
            markdown: false,
            subAgentId: "subagent-1",
          },
          {
            kind: "message",
            itemId: "subagent-1-progress",
            role: "assistant",
            content: "Continuing.",
            markdown: true,
            subAgentId: "subagent-1",
          },
          {
            kind: "tool_group",
            itemId: "subagent-1-tool-1",
            label: "shell",
            status: "completed",
            subAgentId: "subagent-1",
            items: [
              {
                text: "first command",
                metadata: { tool_name: "shell", status: "completed" },
              },
            ],
          },
          {
            kind: "tool_group",
            itemId: "subagent-1-tool-2",
            label: "read_media",
            status: "running",
            subAgentId: "subagent-1",
            items: [
              {
                text: "read file",
                metadata: { tool_name: "read_media", status: "running" },
              },
            ],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Running tool" }}
        itemsVersion={2}
        showSubAgentCards={false}
      />,
    );

    resize();
    await waitFor(() => {
      expect(scrollTo).toHaveBeenCalledWith({
        top: 2000,
        behavior: "auto",
      });
    });
  });
});
