import { i18n } from "@/i18n";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { TimelineItem, UsagePayload } from "../../types";
import {
  activity,
  during,
  navigateMock,
  prompt,
  render,
  reply,
  setupSessionTimeline,
  shell,
  stepTexts,
  stepTriggers,
  thought,
  timeline,
  toggleSteps,
  WORKING,
} from "./SessionTimeline.setup";
import { PromptSlot } from "./TimelineNavigation";
import { projectMainTimelineItems } from "../../sessionTimelineProjection";

const cost = (usd: number, elapsedSeconds: number) => ({
  turnUsage: { usage: { estimated_cost_usd: usd } as UsagePayload, elapsedSeconds },
});

/** Gives the transcript a size, since the test DOM has no layout. */
function sizeViewport(scrollTop: number, scrollHeight = 1000) {
  const viewport = document.querySelector<HTMLElement>("[data-session-scroll-area]")!;
  Object.defineProperties(viewport, {
    clientHeight: { configurable: true, value: 400 },
    scrollHeight: { configurable: true, value: scrollHeight },
  });
  viewport.scrollTop = scrollTop;
  fireEvent.scroll(viewport);
  return viewport;
}

/** Whether every node comes after the one before it. */
function inOrder(...nodes: Element[]) {
  return nodes.every((node, index) => index === 0
    || Boolean(nodes[index - 1].compareDocumentPosition(node) & Node.DOCUMENT_POSITION_FOLLOWING));
}

describe("turn activity", () => {
  setupSessionTimeline();

  it("stays in one line from the first moment to the totals", () => {
    const { rerender } = render(timeline([], { processing: { active: true, phase: "starting", message: null } }));
    const line = activity();
    expect(within(line).getByRole("note")).toHaveAccessibleName("Starting");
    expect(screen.queryByText(/work smart/i)).toBeNull();

    rerender(timeline([shell("pwd", { status: "running" })], WORKING));
    expect(activity()).toBe(line);
    expect(within(line).getByRole("button")).toHaveAccessibleName(/^\w+ 1 shell/);

    rerender(timeline([shell("pwd"), reply("Done")]));
    expect(activity()).toBe(line);
    expect(within(line).getByRole("button")).toHaveAccessibleName("Steps 1 shell");
  });

  it("follows the prompt and ignores retries nobody needs to see", () => {
    const starting = { processing: { active: true, phase: "starting", message: null } } as const;
    const { rerender } = render(timeline([prompt("Do it")], starting));
    const line = activity();
    expect(inOrder(screen.getByText("Do it"), line)).toBe(true);
    rerender(timeline([prompt("Do it"), { ...reply("Retrying... (1/3)"), role: "error" }], starting));
    expect(screen.queryByText(/Retrying/)).toBeNull();
    expect(activity()).toBe(line);
    rerender(timeline([prompt("Do it"), shell("ls", { status: "running" })], WORKING));
    expect(activity()).toBe(line);
  });

  it("says that the agent is answering while the reply streams", () => {
    const processing = { active: true, phase: "model_wait", message: null } as const;
    const { rerender } = render(timeline([prompt("Go"), shell("ls")], { processing }));
    expect(activity()).toHaveTextContent(/^Thinking/);
    rerender(timeline([prompt("Go"), shell("ls"), reply("First")], { processing }));
    const paragraph = screen.getByText("First");
    expect(activity()).toHaveTextContent(/^Answering/);
    rerender(timeline([prompt("Go"), shell("ls"), reply("First", { content: "First chunk" })], { processing }));
    expect(screen.getByText("First chunk")).toBe(paragraph);
  });

  it("holds each phase long enough to read it", () => {
    vi.useFakeTimers();
    const view = (phase: "model_wait" | "tool_execution" | "finalizing") => timeline(
      [thought("Planning")], { processing: { active: true, phase, message: null }, itemsVersion: phase },
    );
    const { rerender } = render(view("model_wait"));
    const line = activity();
    expect(line).toHaveAttribute("data-phase", "model_wait");
    rerender(view("tool_execution"));
    rerender(view("finalizing"));
    expect(line).toHaveAttribute("data-phase", "model_wait");
    act(() => { vi.advanceTimersByTime(900); });
    expect(line).toHaveAttribute("data-phase", "tool_execution");
    expect(line).toHaveTextContent(/^Working/);
    act(() => { vi.advanceTimersByTime(899); });
    expect(line).toHaveAttribute("data-phase", "tool_execution");
    act(() => { vi.advanceTimersByTime(1); });
    expect(line).toHaveAttribute("data-phase", "finalizing");

    // A phase that comes back before its turn leaves no detour behind.
    rerender(view("tool_execution"));
    rerender(view("finalizing"));
    act(() => { vi.advanceTimersByTime(900); });
    expect(line).toHaveAttribute("data-phase", "finalizing");
  });

  it("counts from the prompt of its own turn", () => {
    vi.useFakeTimers({ shouldAdvanceTime: false });
    vi.setSystemTime(new Date("2026-05-14T10:01:00.000Z"));
    render(timeline([
      prompt("First", during(0)), shell("pwd", {}, during(1, 5)), reply("Done", during(6)), prompt("Second", during(60)),
    ], { processing: { active: true, phase: "model_wait", message: null }, turnElapsedSeconds: 120 }));
    expect(within(activity()).getByRole("note")).toHaveAccessibleName("Thinking 0:00");
    act(() => { vi.advanceTimersByTime(2000); });
    expect(within(activity()).getByRole("note")).toHaveAccessibleName("Thinking 0:02");
    expect(activity(0)).toHaveTextContent("0:06");
  });

  it.each([
    ["the first step", during(-2, -1), 120, /0:0[12]$/, /0:0[45]$/],
    ["the reported time when steps have none", undefined, 10, /0:1[01]$/, /0:1[34]$/],
  ])("without a prompt counts from %s", (_, times, turnElapsedSeconds, before, after) => {
    vi.useFakeTimers({ shouldAdvanceTime: false });
    vi.setSystemTime(new Date("2026-05-14T10:00:00.000Z"));
    render(timeline([shell("pwd", { status: "running" }, times)], { ...WORKING, turnElapsedSeconds }));
    const line = within(activity()).getByRole("button");
    expect(line).toHaveAccessibleName(before);
    act(() => { vi.advanceTimersByTime(3000); });
    expect(line).toHaveAccessibleName(after);
  });

  it("starts from the current time after an idle remount", () => {
    vi.useFakeTimers({ shouldAdvanceTime: false });
    const view = timeline([shell("pwd", { status: "running" })], { ...WORKING, turnElapsedSeconds: 10 });
    vi.setSystemTime(new Date("2026-05-14T10:00:00.000Z"));
    render(view).unmount();
    vi.setSystemTime(new Date("2026-05-14T10:02:00.000Z"));
    render(view);
    expect(within(activity()).getByRole("button")).toHaveAccessibleName("Working 1 shell · 0:10");
  });

  it("shows what is going on while the steps are folded", () => {
    const step = (command: string, intent: string) => shell(command, { status: "running", arguments: { command, intent } });
    const { rerender } = render(timeline([prompt("Go"), step("ls", "List repo files")], WORKING));
    expect(activity()).not.toHaveTextContent("List repo files");
    toggleSteps();
    expect(stepTriggers()).toHaveLength(0);
    expect(activity()).toHaveTextContent(/List repo files$/);
    rerender(timeline([prompt("Go"), step("ls", "List repo files"), step("pytest", "Run unit tests")], WORKING));
    expect(activity()).toHaveTextContent(/Run unit tests$/);
    rerender(timeline([prompt("Go"), step("ls", "List repo files"), step("pytest", "Run unit tests"), reply("Done")]));
    expect(activity()).not.toHaveTextContent("Run unit tests");
  });

  it("adds up time and cost for each turn", () => {
    render(timeline([
      prompt("Read", during(0)), shell("cat", {}, during(1, 4)), reply("Done", { ...during(5), ...cost(0.012, 5) }),
      prompt("Run", during(10)), shell("ls", {}, during(11, 13)), reply("Done again", { ...during(14), ...cost(0.045, 4) }),
      prompt("Hi", during(20)), reply("Hello", during(22)),
    ], { turnCostUsd: 0.05 }));
    expect(within(activity(0)).getByRole("button")).toHaveAccessibleName("Steps 1 shell · 0:05 · $0.012");
    expect(within(activity(1)).getByRole("button")).toHaveAccessibleName("Steps 1 shell · 0:04 · $0.045");
    // Without steps there is nothing to open.
    expect(within(activity(2)).getByRole("note")).toHaveAccessibleName("Turn took 0:02 · $0.050");
  });

  it("does not count less than a second", () => {
    render(timeline([
      prompt("Go", during(0)), shell("a", {}, during(0.1, 0.2)), shell("b", {}, during(0.2, 0.3)), reply("Next.", during(0.4)),
      shell("c", {}, during(0.4, 0.5)), reply("Done.", during(0.6)),
    ]));
    expect(within(activity()).getByRole("button")).toHaveAccessibleName("Steps 3 shells, 1 note");
    toggleSteps();
    expect(stepTexts()).toEqual(["a", "b", "c"]);
  });

  it("does not mention the cost before the turn is over", () => {
    render(timeline([shell("pwd")], { ...WORKING, turnElapsedSeconds: 65, turnCostUsd: 0.0723 }));
    expect(activity()).not.toHaveTextContent("$");
  });

  it("is left out when there is nothing to say", () => {
    render(timeline([prompt("Hi", during(0)), reply("Hello", during(0.4))]));
    expect(screen.getByText("Hello")).toBeVisible();
    expect(document.querySelector('[data-timeline-entry="activity"]')).toBeNull();
  });

  it("marks a turn that ended with an error", () => {
    render(timeline([prompt("Go"), shell("ls"), { ...reply("Provider is down"), role: "error" }]));
    expect(activity().querySelector(".lucide-circle-alert")).not.toBeNull();
    expect(screen.getByText("Provider is down")).toBeVisible();
  });

  it("sums up built-in tools by kind and falls back to classes and text", () => {
    render(timeline([{
      kind: "tool_group", itemId: "tools", label: "Tool calls", status: "completed", items: [
        { text: "read_media README.md done", metadata: { tool_name: "read_media", arguments: { path: "README.md" } } },
        { text: "Fetched https://example.com", classes: "tool-call-read-web-url" },
        { text: "web_search pbi-agent done", metadata: { tool_name: "web_search" } },
        { text: "web_search UserService done", classes: "tool-call-web-search" },
        { text: "shell bun run typecheck done", metadata: { tool_name: "shell" } },
        { text: "sub_agent done", metadata: { tool_name: "sub_agent" } },
        { text: "ask_user done", metadata: { tool_name: "ask_user" } },
        { text: "mcp__custom__lookup done", metadata: { tool_name: "mcp__custom__lookup" } },
      ],
    }]));
    expect(within(activity()).getByRole("button"))
      .toHaveAccessibleName("Steps 2 reads, 2 searches, 1 shell, 1 agent, 1 question, 1 other");
  });

  it("rolls the digits when a count goes up", () => {
    const { rerender } = render(timeline([prompt("Go"), shell("one")], WORKING));
    const strip = activity().querySelector('[data-slot="animated-number-strip"]');
    expect(strip).not.toHaveAttribute("data-animating", "true");
    rerender(timeline([prompt("Go"), shell("one"), shell("two")], WORKING));
    expect(activity()).toHaveTextContent("2 shells");
    expect(activity().querySelector('[data-slot="animated-number-strip"]')).toHaveAttribute("data-animating", "true");
  });
});

describe("folding a turn", () => {
  setupSessionTimeline();

  const finished: TimelineItem[] = [
    prompt("Do the work"), shell("first"), reply("Halfway there."),
    { ...reply("Provider overloaded."), role: "notice" }, shell("second"), reply("Final answer."),
  ];

  it("tucks away steps and notes, and keeps the answer and notices", () => {
    render(timeline(finished));
    const line = within(activity()).getByRole("button", { name: "Steps 2 shells, 1 note", expanded: false });
    expect(screen.getByText("Final answer.")).toBeVisible();
    expect(screen.getByText("Provider overloaded.")).toBeVisible();
    expect(screen.queryByText("Halfway there.")).toBeNull();
    expect(stepTriggers()).toHaveLength(0);

    fireEvent.click(line);
    expect(line).toHaveAttribute("aria-expanded", "true");
    expect(stepTexts()).toEqual(["first", "second"]);
    expect(inOrder(
      screen.getByText("Do the work"), line, stepTriggers()[0], screen.getByText("Halfway there."),
      screen.getByText("Provider overloaded."), stepTriggers()[1], screen.getByText("Final answer."),
    )).toBe(true);
    // The details of a step are a click of their own.
    expect(stepTriggers()[0]).toHaveAttribute("aria-expanded", "false");
  });

  it.each([
    ["with an error", [{ ...reply("Stopped before an answer."), role: "error" as const }]],
    ["without any answer", []],
  ])("tucks away the last note when a turn ends %s", (_, end) => {
    render(timeline([prompt("Go"), reply("Still working."), shell("ls"), ...end]));
    expect(screen.queryByText("Still working.")).toBeNull();
    if (end.length) expect(screen.getByText("Stopped before an answer.")).toBeVisible();
    toggleSteps();
    expect(inOrder(screen.getByText("Still working."), stepTriggers()[0])).toBe(true);
  });

  it("shows everything while the turn runs and folds it once at the end", () => {
    const { rerender } = render(timeline(finished, WORKING));
    expect(screen.getByText("Halfway there.")).toBeVisible();
    expect(within(activity()).getByRole("button")).toHaveAttribute("aria-expanded", "true");

    rerender(timeline(finished));
    expect(screen.queryByText("Halfway there.")).toBeNull();

    // From here on only the reader decides.
    toggleSteps();
    rerender(timeline(finished, { turnCostUsd: 0.02 }));
    expect(screen.getByText("Halfway there.")).toBeVisible();
  });

  it("does not open earlier turns again when a new one starts", () => {
    const { rerender } = render(timeline(finished));
    rerender(timeline([...finished, prompt("Next")], WORKING));
    expect(screen.queryByText("Halfway there.")).toBeNull();
    expect(within(activity(0)).getByRole("button")).toHaveAttribute("aria-expanded", "false");
  });

  it("waits until the reader is back at the latest message", async () => {
    const user = userEvent.setup();
    const { rerender } = render(timeline(finished, WORKING));
    sizeViewport(600);
    const viewport = sizeViewport(200);
    await screen.findByRole("button", { name: "Latest activity" });

    rerender(timeline([...finished, reply("One more thing.")]));
    expect(screen.getByText("Halfway there.")).toBeVisible();
    expect(viewport.scrollTop).toBe(200);

    await user.click(screen.getByRole("button", { name: "New messages below" }));
    expect(screen.queryByText("Halfway there.")).toBeNull();
    expect(screen.getByText("One more thing.")).toBeVisible();
  });

  it("stays open while an agent of the turn still works in the background", () => {
    const items = [prompt("Go"), reply("I started a researcher."), shell("sleep", { status: "running" }, { subAgentId: "a" })];
    const { rerender } = render(timeline(items, { subAgents: { a: { title: "Researcher", status: "running" } } }));
    expect(within(activity()).getByRole("button")).toHaveAccessibleName("Working 1 agent, 1 note");
    expect(activity().querySelector('[data-component="text-shimmer"]')).toHaveAttribute("data-active", "true");
    expect(screen.getByText("I started a researcher.")).toBeVisible();
    rerender(timeline(items, { subAgents: { a: { title: "Researcher", status: "completed" } } }));
    expect(screen.queryByText("I started a researcher.")).toBeNull();
  });

  it("does not wait for a call that never reported back", () => {
    render(timeline([prompt("Go"), shell("sleep", { status: "running" })]));
    toggleSteps();
    expect(stepTriggers()[0]).not.toHaveTextContent("running");
    expect(document.querySelector("[data-turn]")).not.toHaveAttribute("data-live");
  });

  const result = prompt("bg", {
    content: '<background_task_result task_id="bg-1">\ntimeout · 3.0s — Sleep a while\nstart\n</background_task_result>',
  });

  it("folds notes after a background result that opens the history", () => {
    render(timeline([result, reply("Looking into it."), shell("check"), reply("All done")]));
    expect(screen.queryByText("Looking into it.")).toBeNull();
    expect(screen.getByText("All done")).toBeVisible();
  });

  it("gives a background result that wakes the session a turn of its own", () => {
    render(timeline([prompt("Go"), shell("start"), reply("Started"), result, shell("check"), reply("All done")]));
    // The first answer was final, so it does not turn into a note.
    expect(screen.getByText("Started")).toBeVisible();
    expect(screen.getByText("All done")).toBeVisible();
    expect(within(activity()).getByRole("button")).toHaveAccessibleName("Steps 1 failed, 1 shell, 1 background result");
    toggleSteps();
    expect(stepTexts()).toEqual(["Sleep a while · timeout · 3.0s", "check"]);
  });

  it("folds the view of one agent when that agent is done", () => {
    const own = { subAgentId: "a" };
    const running = { showSubAgentCards: false, subAgents: { a: { title: "Worker", status: "running" } } };
    const items = [
      prompt("Implement", { ...own, ...during(0) }), shell("one", {}, { ...own, ...during(1, 3) }), reply("Continuing.", { ...own, ...during(4) }),
    ];
    const { rerender } = render(timeline(items, running));
    expect(within(activity()).getByRole("button")).toHaveAttribute("aria-expanded", "true");
    rerender(timeline(
      [...items, shell("two", {}, { ...own, ...during(5, 7) }), reply("Finished.", { ...own, ...during(8) })],
      { showSubAgentCards: false, subAgents: { a: { title: "Worker", status: "completed" } } },
    ));
    expect(within(activity()).getByRole("button", { expanded: false })).toHaveAccessibleName("Steps 2 shells, 1 note · 0:08");
    expect(screen.queryByText("Continuing.")).toBeNull();
  });

  it("keeps the answer of an agent last when work arrives after it", () => {
    const own = { subAgentId: "sa_review.call1" };
    render(timeline([
      prompt("Review", own), reply("Checking", own), reply("Approved", own), thought("Reviewing", own), shell("check", {}, own),
    ], { showSubAgentCards: false, subAgents: { "sa_review.call1": { title: "Advisor", status: "completed" } } }));
    expect(screen.getByText("Approved")).toBeVisible();
    expect(screen.queryByText("Checking")).toBeNull();
    toggleSteps();
    expect(screen.getByText("Checking").closest("[data-note]")).not.toBeNull();
    expect(screen.getByText("Approved").closest("[data-note]")).toBeNull();
    expect(inOrder(document.querySelector("[data-steps]")!, screen.getByText("Approved"))).toBe(true);
  });
});

describe("steps of a turn", () => {
  setupSessionTimeline();

  const steps = (count: number) => Array.from({ length: count }, (_, index) => shell(`step ${index + 1}`));
  const running = (count: number) => timeline([prompt("Go"), ...steps(count)], WORKING);

  it("keeps tools open through interim replies and folds only when the turn ends", () => {
    const { rerender } = render(running(6));
    const interim = [prompt("Go"), ...steps(6), reply("Checking tests.")];
    for (const phase of ["model_wait", "finalizing"] as const) {
      rerender(timeline(interim, { processing: { active: true, phase, message: null } }));
      expect(stepTexts()).toEqual(["step 4", "step 5", "step 6"]);
      expect(screen.getByText("Checking tests.")).toBeVisible();
    }
    const more = [...interim, shell("pytest")];
    rerender(timeline(more, WORKING));
    expect(stepTexts()).toEqual(["pytest"]);
    const finished = [...more, reply("Tests passed.")];
    rerender(timeline(finished, { processing: { active: true, phase: "model_wait", message: null } }));
    expect(stepTexts()).toEqual(["pytest"]);
    rerender(timeline(finished));
    expect(stepTexts()).toEqual([]);
    expect(screen.queryByText("Checking tests.")).toBeNull();
    expect(screen.getByText("Tests passed.")).toBeVisible();
  });

  it("keeps the newest three in view while the agent works", () => {
    const { rerender } = render(running(3));
    expect(stepTexts()).toEqual(["step 1", "step 2", "step 3"]);
    expect(screen.queryByRole("button", { name: /earlier/ })).toBeNull();

    rerender(running(5));
    expect(stepTexts()).toEqual(["step 3", "step 4", "step 5"]);
    const earlier = screen.getByRole("button", { name: "Steps 2 earlier steps", expanded: false });
    fireEvent.click(earlier);
    expect(stepTexts()).toHaveLength(5);
    rerender(running(6));
    expect(stepTexts()).toHaveLength(6);
    fireEvent.click(earlier);
    expect(stepTexts()).toEqual(["step 4", "step 5", "step 6"]);
  });

  it("folds into a line of counts as soon as a note follows", () => {
    const { rerender } = render(running(2));
    rerender(timeline([prompt("Go"), ...steps(2), reply("Now the tests."), shell("pytest")], WORKING));
    expect(stepTexts()).toEqual(["pytest"]);
    const group = screen.getByRole("button", { name: /^Steps 2 shells/, expanded: false });
    expect(inOrder(group, screen.getByText("Now the tests."), stepTriggers()[0])).toBe(true);
    fireEvent.click(group);
    expect(stepTexts()).toEqual(["step 1", "step 2", "pytest"]);
  });

  it("lists every step at once when they are all a turn has", () => {
    render(timeline([prompt("Go"), ...steps(5), reply("Done")]));
    toggleSteps();
    // The activity line already shows the same counts.
    expect(stepTexts()).toHaveLength(5);
    expect(screen.getAllByRole("button", { name: /^Steps/ })).toHaveLength(1);
  });

  it("opens both groups around a note with one click", () => {
    render(timeline([
      prompt("Go", during(0)), shell("a", {}, during(1, 2)), shell("b", {}, during(2, 4)), reply("Continuing.", during(5)),
      // Without times of their own, the messages around them tell.
      shell("c"), shell("d"), reply("Done.", during(12)),
    ]));
    toggleSteps();
    expect(stepTexts()).toEqual(["a", "b", "c", "d"]);
    expect(screen.getAllByRole("button", { name: /^Steps/ })).toHaveLength(1);
  });

  it("opens the details of one step at a time", () => {
    const call = (path: string, result: string) => ({ text: path, metadata: { tool_name: "custom_lookup", arguments: { path }, result } });
    render(timeline([{
      kind: "tool_group", itemId: "tools", label: "Tool calls", status: "completed",
      items: [call("alpha.txt", "ALPHA_CONTENT"), call("beta.txt", "BETA_CONTENT")],
    }]));
    toggleSteps();
    const [alpha, beta] = stepTriggers();
    fireEvent.click(alpha);
    expect(screen.getByText("ALPHA_CONTENT")).toBeInTheDocument();
    fireEvent.click(beta);
    expect(screen.queryByText("ALPHA_CONTENT")).toBeNull();
    expect(screen.getByText("BETA_CONTENT")).toBeInTheDocument();
    expect(alpha).toHaveAttribute("aria-expanded", "false");
    expect(beta).toHaveAttribute("aria-expanded", "true");
  });

  it("keeps an open step pinned when jumping to the latest activity", async () => {
    const user = userEvent.setup();
    const { rerender } = render(running(5));
    sizeViewport(200);
    fireEvent.click(stepTriggers()[0]);
    rerender(running(8));
    expect(stepTexts()).toEqual(["step 3", "step 4", "step 5", "step 6", "step 7", "step 8"]);
    expect(stepTriggers()[0]).toHaveAttribute("aria-expanded", "true");

    await user.click(await screen.findByRole("button", { name: "Latest activity" }));
    expect(stepTriggers()[0]).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(stepTriggers()[0]);
    expect(stepTexts()).toEqual(["step 6", "step 7", "step 8"]);
  });

  it("keeps the last live tool open across repeated scrolls to the bottom", async () => {
    render(timeline([prompt("Go"), ...steps(4), shell("step 5", { status: "running" })], WORKING));
    const last = stepTriggers()[2];
    for (let attempt = 0; attempt < 2; attempt++) {
      fireEvent.click(last);
      sizeViewport(200);
      await screen.findByRole("button", { name: "Latest activity" });
      sizeViewport(600);
      await waitFor(() => expect(screen.queryByRole("button", { name: "Latest activity" })).toBeNull());
      expect(last).toHaveAttribute("aria-expanded", "true");
      fireEvent.click(last);
      expect(last).toHaveAttribute("aria-expanded", "false");
    }
  });

  it("relabels completed turn summaries and open steps when the language changes", async () => {
    const failed = (command: string) => shell(command, { status: "completed", result: { exit_code: 1 } });
    render(timeline([failed("first"), failed("second"), reply("Answer")]));
    const summary = toggleSteps();
    const step = stepTriggers()[0];
    expect(summary).toHaveAccessibleName("Steps 2 failed, 2 shells");
    try {
      await act(async () => { await i18n.changeLanguage("fr"); });
      expect(summary).toHaveAccessibleName("Étapes 2 échecs, 2 shells");
      expect(step).toHaveAccessibleName("échec Commande first");
    } finally {
      await act(async () => { await i18n.changeLanguage("en"); });
    }
  });

  it("points out a failed command and stays neutral about diagnostics of a good one", () => {
    const check = (exit_code: number) => shell(`check ${exit_code}`, { status: "completed", result: { exit_code, stderr: "diagnostic" } });
    render(timeline([check(1), check(0)]));
    expect(within(activity()).getByRole("button")).toHaveAccessibleName("Steps 1 failed, 2 shells");
    toggleSteps();
    const [bad, good] = stepTriggers();
    expect(bad).toHaveAccessibleName(/^failed .*check 1$/);
    expect(bad.querySelector(".lucide-circle-alert")).not.toBeNull();
    expect(good).toHaveAccessibleName(/^completed .*check 0$/);
    expect(good.querySelector(".lucide-circle-alert")).toBeNull();
    fireEvent.click(bad);
    expect(screen.getByText("Exit 1")).toBeInTheDocument();
    expect(screen.getByText("diagnostic")).toBeInTheDocument();
  });

  it("titles reasoning with its first line", () => {
    render(timeline([thought("**Weighing options**\n\nBoth would work."), shell("ls")]));
    toggleSteps();
    const [reasoning] = stepTriggers();
    expect(reasoning).toHaveAccessibleName("Thinking Weighing options");
    expect(screen.queryByText("Both would work.")).toBeNull();
    fireEvent.click(reasoning);
    expect(screen.getByText("Both would work.")).toBeInTheDocument();
  });

  it.each([
    ["ask_user", "message-circle-question-mark"],
    ["read_media", "image"],
    ["read_web_url", "globe"],
    ["shell", "terminal"],
    ["sub_agent", "bot"],
    ["web_search", "search"],
    ["custom_tool", "wrench"],
  ])("shows the icon and intent of %s", (tool_name, icon) => {
    render(timeline([shell("call", { tool_name, command: undefined, status: "running", arguments: { intent: "Check files" } })], WORKING));
    expect(stepTriggers()[0].querySelector("svg")).toHaveClass(`lucide-${icon}`);
    expect(stepTexts()).toEqual(["Check files"]);
  });

  it("names the target of a call that gave no intent", () => {
    render(timeline([shell("inspected", { tool_name: "read_media", command: undefined, arguments: { path: "assets/logo.png" } })]));
    toggleSteps();
    expect(stepTriggers()[0]).toHaveAccessibleName(/Read media assets\/logo\.png$/);
  });
});

describe("agents in a turn", () => {
  setupSessionTimeline();

  const agent = (title: string, extra = {}) => ({ title, status: "completed", ...extra });

  it("shows one card per agent, however their work interleaves", () => {
    render(timeline([
      prompt("Research this"), thought("Researcher plan", { subAgentId: "a" }), shell("Designer look", {}, { subAgentId: "b" }),
      thought("Researcher synthesis", { subAgentId: "a" }), shell("Tester check", {}, { subAgentId: "c" }), reply("Done"),
    ], { subAgents: { a: agent("Researcher"), b: agent("Designer"), c: agent("Tester") } }));
    expect(within(activity()).getByRole("button")).toHaveAccessibleName("Steps 3 agents");
    expect(screen.queryByText("Researcher")).toBeNull();
    toggleSteps();
    expect(screen.queryByText("Researcher plan")).toBeNull();
    expect(screen.getAllByText("Researcher")).toHaveLength(1);
    expect(inOrder(screen.getByText("Researcher"), screen.getByText("Designer"), screen.getByText("Tester"))).toBe(true);
  });

  it("sums up what each agent did and how long it took", () => {
    const own = [
      [thought("Plan", { subAgentId: "a" }), thought("Synthesis", { subAgentId: "a" })],
      [shell("Look", {}, { subAgentId: "b" })],
      [shell("Check", {}, { subAgentId: "c", ...during(1, 4) })],
    ];
    render(timeline(own.flat(), {
      subAgents: { a: agent("Researcher"), b: agent("Designer", { turnElapsedSeconds: 65 }), c: agent("Tester") },
      subAgentItems: { a: own[0], b: own[1], c: own[2] },
      parentSessionId: "session-1", turnElapsedSeconds: 900, turnCostUsd: 1.23,
    }));
    toggleSteps();
    const cards = [...document.querySelectorAll("[data-sub-agent-card]")];
    // Time and cost of the whole turn say nothing about a single agent.
    expect(cards.map((card) => card.getAttribute("aria-label"))).toEqual([
      "Open Researcher agent session, 2 thoughts, completed",
      "Open Designer agent session, 1 shell · 1:05, completed",
      "Open Tester agent session, 1 shell · 0:03, completed",
    ]);
  });

  it("carries the time of an agent into the turn", () => {
    const items = [thought("Planning", { subAgentId: "a", ...during(1) }), shell("Read", {}, { subAgentId: "a", ...during(2, 4) })];
    const projection = projectMainTimelineItems(items);
    render(timeline(projection.items, { subAgentItems: { a: items }, subAgents: { a: agent("Researcher") } }));
    expect(within(activity()).getByRole("button")).toHaveAccessibleName("Steps 1 agent · 0:03");
  });

  it("opens the session of an agent", () => {
    render(timeline([reply("Hidden transcript", { subAgentId: "a" })], {
      subAgents: { a: agent("Researcher · Read the LICENSE file. · low") }, parentSessionId: "parent",
    }));
    toggleSteps();
    expect(screen.queryByText("Hidden transcript")).toBeNull();
    expect(screen.queryByText(/LICENSE/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Open Researcher agent session/ }));
    expect(navigateMock).toHaveBeenCalledWith("/sessions/parent/sub-agents/a");
  });

  it("signs the messages of an agent with its name only", () => {
    render(timeline([reply("Sub-agent answer", { subAgentId: "a" })], {
      showSubAgentCards: false, subAgents: { a: agent("Dionysus · Read the LICENSE file. · low") },
    }));
    expect(screen.getByText("Dionysus")).toBeInTheDocument();
    expect(screen.queryByText(/LICENSE|low/)).toBeNull();
  });
});

describe("following the agent", () => {
  setupSessionTimeline();

  const running = (count: number) => timeline(
    [prompt("Go"), ...Array.from({ length: count }, (_, index) => shell(`step ${index + 1}`))], WORKING,
  );

  it.each([
    ["scrolls up", () => { sizeViewport(200); }],
    ["opens a step", () => { fireEvent.click(stepTriggers()[0]); }],
    ["copies something", () => { fireEvent.copy(document.querySelector("[data-session-scroll-area]")!); }],
    ["selects text", () => {
      document.getSelection()!.selectAllChildren(document.querySelector("[data-session-scroll-area]")!);
      fireEvent(document, new Event("selectionchange"));
      document.getSelection()!.removeAllRanges();
    }],
    ["writes a follow-up", () => {
      const draft = document.body.appendChild(document.createElement("form"));
      draft.dataset.composer = "";
      draft.innerHTML = "<textarea></textarea>";
      fireEvent.input(draft.firstElementChild!, { target: { value: "More details" } });
      draft.remove();
    }],
  ])("stops when the reader %s, and resumes on request", async (_, interrupt) => {
    const user = userEvent.setup();
    const { rerender } = render(running(4));
    // The end moves away right after the last scroll, as when new steps arrive.
    const viewport = sizeViewport(600);
    interrupt();
    Object.defineProperty(viewport, "scrollHeight", { configurable: true, value: 1400 });
    const latest = await screen.findByRole("button", { name: "Latest activity" });
    const scroll = vi.spyOn(viewport, "scrollTo");
    scroll.mockClear();
    rerender(running(6));
    expect(scroll).not.toHaveBeenCalled();
    await user.click(latest);
    expect(scroll).toHaveBeenCalledWith({ top: 1000, behavior: "instant" });
    await waitFor(() => expect(screen.queryByRole("button", { name: "Latest activity" })).toBeNull());
  });

  it("resumes when the reader scrolls back to the end", async () => {
    render(running(4));
    sizeViewport(600);
    sizeViewport(200);
    await screen.findByRole("button", { name: "Latest activity" });
    sizeViewport(600);
    await waitFor(() => expect(screen.queryByRole("button", { name: "Latest activity" })).toBeNull());
  });
});

describe("prompts along the edge", () => {
  setupSessionTimeline();

  const items = [
    prompt("First question", during(0)), reply("First answer", { ...during(65), ...cost(0.012, 65) }),
    prompt("Second question", during(70)), reply("Second answer", during(75)),
  ];

  /** Places each prompt, 40px high, at a distance from the top of the viewport. */
  function placePrompts(tops: Record<string, number>) {
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
      const turn = this.dataset.messageId ?? this.closest<HTMLElement>("[data-turn]")?.dataset.turn;
      return turn && turn in tops ? new DOMRect(0, tops[turn], 320, 40) : new DOMRect(0, 0, 320, 400);
    });
  }

  it("needs more than one prompt", () => {
    render(timeline(items.slice(0, 2)));
    expect(screen.queryByRole("toolbar", { name: "Prompts in this session" })).toBeNull();
  });

  it("marks the prompt being read, and jumps to another one", async () => {
    const user = userEvent.setup();
    placePrompts({ "First question": -500, "Second question": 120 });
    render(timeline(items));
    const viewport = sizeViewport(500, 1600);
    const [first, second] = within(screen.getByRole("toolbar", { name: "Prompts in this session" })).getAllByRole("button");
    expect(first).toHaveAccessibleName("Go to prompt: First question");
    await waitFor(() => expect(second).toHaveAttribute("aria-current", "true"));
    expect(first).not.toHaveAttribute("aria-current");

    await user.hover(first);
    expect(await screen.findByRole("tooltip")).toHaveTextContent("First question1:05 · $0.012");

    const scroll = vi.spyOn(viewport, "scrollTo");
    await user.click(first);
    expect(scroll).toHaveBeenLastCalledWith({ top: 0, behavior: "smooth" });
  });

  it("repeats the prompt next to the title once it scrolled out of sight", async () => {
    const user = userEvent.setup();
    const slot = document.body.appendChild(document.createElement("span"));
    placePrompts({ "First question": -500, "Second question": 300 });
    render(<PromptSlot value={slot}>{timeline(items)}</PromptSlot>);
    const viewport = sizeViewport(500, 1600);
    const back = await within(slot).findByRole("button", { name: "Back to prompt: First question" });
    const scroll = vi.spyOn(viewport, "scrollTo");
    await user.click(back);
    expect(scroll).toHaveBeenLastCalledWith({ top: 0, behavior: "smooth" });

    placePrompts({ "First question": 40, "Second question": 700 });
    fireEvent.scroll(viewport);
    await waitFor(() => expect(within(slot).queryByRole("button")).toBeNull());
    slot.remove();
  });
});
