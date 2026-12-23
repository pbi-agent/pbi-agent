// Browser benchmark for streamed answers: run `bun run web:bench`, then open the
// printed URL. It drives the real SessionTimeline with cumulative preview
// snapshots and times each update, including style and layout. Add `?demo` to
// watch one answer with every kind of content stream at the live update rate.
import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { SessionTimeline } from "../src/components/session/SessionTimeline";
import { ThemeProvider } from "../src/components/ThemeProvider";
import { TooltipProvider } from "../src/components/ui/tooltip";
import type { TimelineItem } from "../src/types";
import answer from "./demo.md?raw";
import "./styles.css";

const UPDATES = 60;
const CHARS_PER_UPDATE = 40;
const DEMO_CHARS = 12;
const FRAME_MS = 16;

const code = Array.from({ length: 24 }, (_, i) =>
  i % 6 === 0 ? "" : `export const value${i} = compute(${i}, "label ${i}"); // step ${i}`).join("\n");
const section = (n: number) => `## Step ${n}

Some **bold** prose with \`inline code\`, a [source](https://example.com/${n}) and *emphasis*, long enough to wrap like a real answer does.

- First point with **detail**
- Second point about [the docs](https://example.com/docs)

| Name | Value | Notes |
| --- | --- | --- |
| alpha | ${n} | ok |
| beta | ${n * 2} | slow |

\`\`\`ts
${code}
\`\`\`

`;
const repeat = (kb: number, part: (n: number) => string) => {
  let text = "";
  for (let n = 1; text.length < kb * 1024; n++) text += part(n);
  return text;
};
const prose = "The final paragraph keeps **growing** while words arrive one after another. ".repeat(40);
const codeLines = Array.from({ length: 1200 }, (_, i) => `const row${i} = await load(${i}, { retry: true });`).join("\n");

const cases = [
  ...[5, 20, 40].map(kb => ({ name: `mixed ${kb} KB, prose tail`, start: repeat(kb, section), tail: prose })),
  { name: "20 KB open code block", start: `Here it is:\n\n\`\`\`ts\n${codeLines.slice(0, 20 * 1024)}`, tail: codeLines.slice(20 * 1024) },
];

const base = { kind: "message" as const, markdown: true, createdAt: "2026-01-01T00:00:00Z", updatedAt: "2026-01-01T00:00:00Z" };
const history: TimelineItem[] = Array.from({ length: 10 }, (_, i): TimelineItem[] => [
  { ...base, itemId: `u${i}`, role: "user", content: `Question ${i}`, markdown: false },
  { ...base, itemId: `a${i}`, role: "assistant", content: section(i) },
]).flat();
const noSubAgents = {};
const processing = { active: true, phase: "model_wait" as const, message: null, active_tool_count: 0 };
const client = new QueryClient();

function Timeline({ content, version, past = history }: { content: string; version: number; past?: TimelineItem[] }) {
  const items: TimelineItem[] = [
    ...past,
    { ...base, itemId: "u-live", role: "user", content: "Why is my sales report slow?", markdown: false },
    { ...base, itemId: "live", role: "assistant", content, transient: true },
  ];
  return (
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <ThemeProvider><TooltipProvider>
          <div className="flex h-screen flex-col">
            <SessionTimeline items={items} itemsVersion={version} subAgents={noSubAgents}
              connection="connected" waitMessage={null} processing={processing} />
          </div>
        </TooltipProvider></ThemeProvider>
      </MemoryRouter>
    </QueryClientProvider>
  );
}

const nextTask = () => new Promise(resolve => setTimeout(resolve, 0));

async function run({ name, start, tail }: (typeof cases)[number]) {
  const host = document.body.appendChild(document.createElement("div"));
  const root = createRoot(host);
  flushSync(() => root.render(<Timeline content={start} version={0} />));
  // Let lazy chunks load and the first highlight settle.
  await new Promise(resolve => setTimeout(resolve, 1500));
  const times: number[] = [];
  for (let i = 1; i <= UPDATES; i++) {
    const content = start + tail.slice(0, i * CHARS_PER_UPDATE);
    const before = performance.now();
    flushSync(() => root.render(<Timeline content={content} version={i} />));
    void host.offsetHeight;
    times.push(performance.now() - before);
    await nextTask();
  }
  root.unmount();
  host.remove();
  times.sort((a, b) => a - b);
  const at = (q: number) => Number(times[Math.floor(q * (times.length - 1))].toFixed(1));
  return { name, median: at(0.5), p95: at(0.95), max: at(1), "over 16 ms": times.filter(t => t > FRAME_MS).length };
}

async function benchmark() {
  const results = [];
  for (const item of cases) results.push(await run(item));
  const output = document.body.appendChild(document.createElement("pre"));
  output.id = "results";
  output.textContent = JSON.stringify(results, null, 2);
  console.table(results);
}

/** Streams a scripted answer. `&from=` and `&until=` take text to start or stop at, `&theme=light` switches theme. */
async function demo(from: string | null, until: string | null) {
  const root = createRoot(document.getElementById("root")!);
  const stop = until ? answer.indexOf(until) + until.length : answer.length;
  const begin = from ? Math.max(0, answer.indexOf(from)) : 0;
  for (let end = begin; end < stop + DEMO_CHARS; end += DEMO_CHARS) {
    root.render(<Timeline past={[]} content={answer.slice(0, Math.min(end, stop))} version={end} />);
    await new Promise(resolve => setTimeout(resolve, 50));
  }
  document.body.dataset.done = "true";
}

const query = new URLSearchParams(location.search);
// Same storage key as the app: system, prism, light or dark.
localStorage.setItem("pbi-agent-theme", query.get("theme") ?? "prism");
await (query.has("demo") ? demo(query.get("from"), query.get("until")) : benchmark());
