// Prototype: compares places for the TODO.md progress strip, using the app's
// own composer, footer and tokens. Delete it once one variant is built.
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ChevronDownIcon, FolderIcon, GitBranchIcon, StepForwardIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import "../../../webapp/src/i18n";
import { Composer } from "../../../webapp/src/components/session/Composer";
import { UsageBar } from "../../../webapp/src/components/session/UsageBar";
import { Button } from "../../../webapp/src/components/ui/button";
import { Segmented, SegmentedItem } from "../../../webapp/src/components/ui/segmented";
import { StatusLine, StatusLineGroup, StatusLineItem } from "../../../webapp/src/components/ui/status-line";
import { TooltipProvider } from "../../../webapp/src/components/ui/tooltip";
import type { UsagePayload } from "../../../webapp/src/types";
import { FooterChip, RowInDeck, StripAbove, type Step } from "./variants";
import "./styles.css";

// No server here: every request answers "not found".
window.fetch = () => Promise.resolve(new Response("{}", { status: 404, headers: { "content-type": "application/json" } }));

const TEXTS = [
  "Inspect the corpus format and pick sources",
  "Write the loader and split long documents",
  "Prepare corpus and query set",
  "Run the baseline retrieval",
  "Compare rankers on recall and latency",
  "Write up results and next steps",
];
const LONG = Array.from({ length: 48 }, (_, i) => `${["Migrate", "Test", "Review", "Document"][i % 4]} module ${Math.floor(i / 4) + 1}`);

type Scenario = "working" | "long" | "blocked" | "finished" | "none";
const SCENARIOS: Record<Scenario, { label: string; steps: Step[] }> = {
  working: { label: "6 steps", steps: at(TEXTS, 2) },
  long: { label: "48 steps", steps: at(LONG, 19) },
  blocked: { label: "Blocked", steps: at(TEXTS, 3, "blocked") },
  finished: { label: "All done", steps: at(TEXTS, TEXTS.length) },
  none: { label: "No TODO.md", steps: [] },
};

function at(texts: string[], current: number, status: Step["status"] = "progress"): Step[] {
  return texts.map((text, i) => ({ text, status: i < current ? "done" : i === current ? status : "pending" }));
}

function advance(steps: Step[]): Step[] {
  const done = steps.filter((step) => step.status === "done").length;
  const texts = steps.map((step) => step.text);
  return at(texts, done >= steps.length ? 0 : done + 1);
}

type Place = "above" | "deck" | "footer";
const VARIANTS: { place: Place; title: string; text: string }[] = [
  { place: "above", title: "A. Strip above the message box", text: "Closest to your screenshot. Easiest to read, and costs about 50 px of chat height." },
  { place: "deck", title: "B. Row inside the frame", text: "The same information on one 24 px row. Segments are narrower, and on a phone 48 steps shrink to about 1 px each." },
  { place: "footer", title: "C. Footer chip", text: "Costs no height. Shows only a count; hover names the current step and a press lists them all." },
];

const USAGE = { context_tokens: 62_000, input_tokens: 58_000, cached_input_tokens: 40_000, output_tokens: 4_000, reasoning_tokens: 1_200 } as unknown as UsagePayload;
const nothing = () => Promise.resolve();

function Deck({ place, steps, onOpen }: { place: Place; steps: Step[]; onOpen: (index: number) => void }) {
  const props = { steps, onOpen };
  return (
    <div className="shrink-0 px-3 pb-3 @3xl/chat:px-6">
      <div className="mx-auto w-full max-w-4xl">
        {place === "above" ? <StripAbove {...props} /> : null}
        <div data-session-deck="" className="rounded-xl border bg-sidebar p-1">
          {place === "deck" ? <RowInDeck {...props} /> : null}
          <Composer
            inputEnabled={false} sessionEnded={false} liveSessionId="demo" supportsImageInputs interactiveMode={false}
            isSubmitting={false} isProcessing canQueueFollowUp canInterrupt onSubmit={nothing}
          />
          <StatusLine density="compact" className="mt-1.5">
            <StatusLineGroup>
              <StatusLineItem><FolderIcon /><span className="text-foreground">my-project</span></StatusLineItem>
              <StatusLineItem className="hidden @lg/chat:inline-flex"><GitBranchIcon />feat/retrieval</StatusLineItem>
              <StatusLineItem><span className="text-usage-amber tabular-nums">±4</span></StatusLineItem>
              {place === "footer" ? <FooterChip {...props} /> : null}
            </StatusLineGroup>
            <StatusLineGroup className="ml-auto">
              <UsageBar compactThreshold={200_000} usage={USAGE} />
              <StatusLineItem>Default<ChevronDownIcon className="opacity-60" /></StatusLineItem>
            </StatusLineGroup>
          </StatusLine>
        </div>
      </div>
    </div>
  );
}

function Chat({ narrow, children }: { narrow: boolean; children: ReactNode }) {
  return (
    <div className={cn("@container/chat flex flex-col overflow-hidden rounded-xl border bg-background", narrow && "mx-auto w-full max-w-[390px]")}>
      <div className="px-3 @3xl/chat:px-6">
        <div className="mx-auto flex w-full max-w-4xl flex-col gap-4 px-2 pt-5 pb-6 text-sm leading-relaxed">
          <p className="ml-auto max-w-[85%] rounded-xl bg-muted px-3 py-2">Build a small retrieval benchmark for our docs.</p>
          <p>The loader is in place and splits long documents at headings. I'm now sampling queries from real searches so the set matches what people ask.</p>
        </div>
      </div>
      {children}
    </div>
  );
}

function Variant({ place, title, text, steps, narrow }: (typeof VARIANTS)[number] & { steps: Step[]; narrow: boolean }) {
  const [opened, setOpened] = useState<number | null>(null);
  useEffect(() => {
    if (opened === null) return;
    const timer = window.setTimeout(() => setOpened(null), 2500);
    return () => window.clearTimeout(timer);
  }, [opened]);
  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-col gap-1">
        <h2 className="text-lg font-semibold">{title}</h2>
        <p className="max-w-2xl text-sm text-muted-foreground" aria-live="polite">
          {opened === null ? text : <span className="text-foreground">In the app, this opens the Todo tab at step {opened + 1}.</span>}
        </p>
      </div>
      <Chat narrow={narrow}><Deck place={place} steps={steps} onOpen={setOpened} /></Chat>
    </section>
  );
}

type Theme = "prism" | "dark" | "light";
function startTheme(): Theme {
  const set = document.documentElement.dataset.theme;
  if (set === "dark" || set === "light") return set;
  return matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
}

function Page() {
  const [scenario, setScenario] = useState<Scenario>("working");
  const [steps, setSteps] = useState(SCENARIOS.working.steps);
  const [theme, setTheme] = useState<Theme>(startTheme);
  const [width, setWidth] = useState<"full" | "phone">("full");
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.documentElement.classList.toggle("dark", theme !== "light");
  }, [theme]);
  const client = useMemo(() => new QueryClient({ defaultOptions: { queries: { retry: false } } }), []);
  return (
    <QueryClientProvider client={client}>
      <TooltipProvider>
        <main className="mx-auto flex w-full max-w-4xl flex-col gap-10 px-4 pt-8 pb-16">
          <header className="flex flex-col gap-2">
            <h1 className="text-3xl font-semibold tracking-tight">Todo progress in the chat</h1>
            <p className="max-w-2xl text-sm text-muted-foreground">
              Three places for the same progress strip, built with the app's own message box and themes. Hover, tap or use the arrow keys on a segment to read its step. The tasks are examples.
            </p>
          </header>
          <div className="sticky top-0 z-40 -mx-4 flex flex-wrap items-center gap-2 border-b bg-background px-4 py-3">
            <Segmented aria-label="Example list" value={scenario} onValueChange={(next) => { setScenario(next); setSteps(SCENARIOS[next].steps); }}>
              {(Object.keys(SCENARIOS) as Scenario[]).map((id) => <SegmentedItem key={id} value={id}>{SCENARIOS[id].label}</SegmentedItem>)}
            </Segmented>
            <Button size="xs" variant="outline" disabled={!steps.length} onClick={() => setSteps(advance)}>
              <StepForwardIcon data-icon="inline-start" />Finish a step
            </Button>
            <Segmented aria-label="Theme" value={theme} onValueChange={setTheme} className="sm:ml-auto">
              {(["prism", "dark", "light"] as const).map((id) => <SegmentedItem key={id} value={id} className="capitalize">{id}</SegmentedItem>)}
            </Segmented>
            <Segmented aria-label="Width" value={width} onValueChange={setWidth} className="hidden sm:flex">
              <SegmentedItem value="full">Wide</SegmentedItem>
              <SegmentedItem value="phone">Phone</SegmentedItem>
            </Segmented>
          </div>
          {VARIANTS.map((variant) => <Variant key={variant.place} {...variant} steps={steps} narrow={width === "phone"} />)}
        </main>
      </TooltipProvider>
    </QueryClientProvider>
  );
}

createRoot(document.getElementById("root")!).render(<Page />);
