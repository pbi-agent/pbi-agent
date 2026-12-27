import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import { createContext, useContext, memo, useEffect, useId, useImperativeHandle, useLayoutEffect, useRef, useState, type ReactNode, type Ref, type RefObject } from "react";
import { CopyIcon, DownloadIcon, EllipsisIcon, ImageIcon, MaximizeIcon } from "lucide-react";
import { ImageLightbox } from "../session/ImageLightbox";
import { Skeleton } from "../ui/skeleton";
import { Button } from "../ui/button";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "../ui/tooltip";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "../ui/dropdown-menu";
import { downloadBlob } from "@/lib/download";
import { writeClipboardText } from "./CopyShortcut";

/** SVG source that looks the same outside the page, with theme colors resolved. */
function standaloneSvg(svg: SVGSVGElement): string {
  const copy = svg.cloneNode(true) as SVGSVGElement;
  const computed = getComputedStyle(svg);
  for (const name of Array.from(svg.style).filter(property => property.startsWith("--_"))) {
    copy.style.setProperty(name, computed.getPropertyValue(name));
  }
  copy.style.fontFamily = computed.fontFamily;
  copy.style.background = "var(--_bg)";
  return new XMLSerializer().serializeToString(copy);
}

/** null: an already played live fence remounted after Markdown regrouping. */
export const DiagramFinished = createContext<(() => void) | null | undefined>(undefined);

export function DiagramSkeleton() {
  const { t: msg } = useTranslation("ui");
  return <Skeleton className="my-3 h-32" role="status" aria-label={msg("other.preparingDiagram")} />;
}

/** Undefined while pending, null when the source must be shown instead. */
export function useDiagram(text: string | null): string | null | undefined {
  const finish = useContext(DiagramFinished);
  const id = useId();
  const [diagram, setDiagram] = useState<{ text: string; svg: string | null }>();

  useEffect(() => {
    if (text === null) return;
    let cancelled = false;
    // Wait for streaming edits to settle before doing synchronous layout.
    const timer = setTimeout(() => {
      void import("pele").then(({ render }) => {
        if (cancelled) return;
        const { svg } = render(text, {
          idPrefix: `diagram-${id.replace(/[^\w-]/g, "")}-`,
          links: false,
          images: false,
          responsive: false,
        });
        setDiagram({ text, svg });
      }).catch(() => {
        if (!cancelled) setDiagram({ text, svg: null });
      });
    }, 100);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [id, text]);

  const svg = diagram?.text === text ? diagram?.svg : undefined;
  useEffect(() => {
    if (svg === null) finish?.();
  }, [svg, finish]);
  return svg;
}

// Generated flowchart IDs are L_<from>_<to>_<counter>. Node names can
// contain underscores. For ambiguous or custom IDs, wait for all candidates.
function connectorStep(id: string, positions: Map<string | null, number>, last: number) {
  if (!id.startsWith("L_")) return last;
  const pair = id.slice(2, id.lastIndexOf("_"));
  let step = -1;
  for (let split = pair.indexOf("_"); split !== -1; split = pair.indexOf("_", split + 1)) {
    const from = positions.get(pair.slice(0, split));
    const to = positions.get(pair.slice(split + 1));
    if (from !== undefined && to !== undefined) step = Math.max(step, from, to);
  }
  return step === -1 ? last : step;
}

// Pele paints nodes, connectors and labels in separate layers. Fade the
// corresponding parts together without changing the markup used for export.
function revealDiagram(svg: SVGSVGElement, frame: HTMLElement | null) {
  if (!svg.animate || window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
  const sequence = svg.classList.contains("pele-sequence");
  const nodes = sequence ? [] : [...svg.querySelectorAll(".pele-node")];
  const edges = [...svg.querySelectorAll(".pele-edge")];
  const labels = new Map(Array.from(svg.querySelectorAll(".pele-edge-label"), label => [label.getAttribute("data-id"), label]));
  const steps: Element[][] = nodes.map(node => [node]);
  const positions = new Map(nodes.map((node, index) => [node.getAttribute("data-id"), index]));
  const flowchart = svg.classList.contains("pele-flowchart") && nodes.length > 0;
  edges.forEach((edge, index) => {
    const step = flowchart ? connectorStep(edge.getAttribute("data-id") ?? "", positions, nodes.length - 1)
      : sequence ? index : index + 1;
    const group = steps[step] ??= [];
    group.push(edge);
    const label = labels.get(edge.getAttribute("data-id"));
    if (label) group.push(label);
  });
  if (!steps.length) {
    for (const group of svg.querySelectorAll(":scope > g")) steps.push([group]);
  }
  const interval = Math.min(440, 6000 / steps.length);
  const animations = steps.flatMap((group, index) => group.map(element =>
    element.animate([{ opacity: 0 }, { opacity: 1 }], {
      delay: index * interval, duration: 640, easing: "ease-out", fill: "backwards",
    }),
  ));
  if (frame && steps.length) animations.push(expandDiagram(frame, steps, interval));
  return animations;
}

// Grow the live block rather than inserting the whole SVG height at once.
// MessageScroller follows content resizes and already handles manual scroll-away.
function expandDiagram(frame: HTMLElement, steps: Element[][], interval: number) {
  const { top, height } = frame.getBoundingClientRect();
  let bottom = Math.min(128, height);
  const frames: Keyframe[] = [{ height: `${bottom}px` }];
  for (const group of steps) {
    for (const part of group) {
      bottom = Math.max(bottom, part.getBoundingClientRect().bottom - top + 12);
    }
    frames.push({ height: `${Math.min(bottom, height)}px` });
  }
  frames[frames.length - 1].height = `${height}px`;
  return frame.animate(frames, { duration: steps.length * interval });
}

async function diagramPng(source: string): Promise<Blob> {
  const image = new Image();
  image.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(source)}`;
  await image.decode();
  const { naturalWidth: width, naturalHeight: height } = image;
  const scale = Math.min(2, 8192 / Math.max(width, height), Math.sqrt(16_000_000 / (width * height)));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(width * scale));
  canvas.height = Math.max(1, Math.round(height * scale));
  const context = canvas.getContext("2d");
  if (!context) throw new Error(msg("other.canvasUnavailable"));
  context.drawImage(image, 0, 0, canvas.width, canvas.height);
  return new Promise((resolve, reject) => {
    canvas.toBlob(blob => blob ? resolve(blob) : reject(new Error(msg("other.pngEncodingFailed"))), "image/png");
  });
}

export const DiagramView = memo(function DiagramView({ svg, ref, expand = false }: {
  svg: string; ref?: Ref<HTMLDivElement>; expand?: boolean;
}) {
  const finish = useContext(DiagramFinished);
  const frame = useRef<HTMLDivElement>(null);
  const root = useRef<HTMLDivElement>(null);
  useImperativeHandle(ref, () => root.current!, []);
  useLayoutEffect(() => {
    if (finish === null) return;
    const element = root.current?.querySelector("svg");
    const animations = element && revealDiagram(element, expand ? frame.current : null);
    if (!animations?.length) {
      finish?.();
      return;
    }
    let active = true;
    if (finish) {
      void Promise.allSettled(animations.map(animation => animation.finished)).then(() => {
        if (active) finish();
      });
    }
    return () => {
      active = false;
      animations.forEach(animation => animation.cancel());
    };
  }, [svg, expand, finish]);
  return (
    <div ref={frame} className="overflow-clip">
      <div
        ref={root}
        className="mermaid-diagram overflow-x-auto bg-background p-3"
        dangerouslySetInnerHTML={{ __html: svg }}
      />
    </div>
  );
});

/** Download and fullscreen controls for the diagram rendered in `container`. */
export function DiagramActions({ text, svg, container }: { text: string; svg: string; container: RefObject<HTMLDivElement | null> }) {
  const { t: msg } = useTranslation("ui");
  const [expanded, setExpanded] = useState<string>();
  const [feedback, setFeedback] = useState("");
  useEffect(() => {
    if (!feedback) return;
    const timer = setTimeout(() => setFeedback(""), 3000);
    return () => clearTimeout(timer);
  }, [feedback]);
  const source = () => {
    const element = container.current?.querySelector("svg");
    return element ? standaloneSvg(element) : svg;
  };
  async function perform(action: "image" | "raw" | "svg" | "png") {
    const copying = action === "image" || action === "raw";
    try {
      if (action === "image") {
        // Pass a promise so clipboard.write runs during the user gesture.
        await navigator.clipboard.write([new ClipboardItem({ "image/png": diagramPng(source()) })]);
      } else if (action === "raw") {
        await writeClipboardText(text);
      } else if (action === "svg") {
        downloadBlob("diagram.svg", source(), "image/svg+xml");
      } else {
        downloadBlob("diagram.png", await diagramPng(source()), "image/png");
      }
      setFeedback(copying ? msg("other.copied") : "");
    } catch {
      setFeedback(copying ? msg("common.copyFailed") : msg("other.downloadFailed"));
    }
  }
  return (
    <>
      <span role="status" className="text-xs text-muted-foreground">{feedback}</span>
      <TooltipProvider>
        <Tooltip>
          <TooltipTrigger asChild>
            <Button
              type="button"
              variant="outline"
              size="icon-xs"
              aria-label={msg("other.viewDiagramFullscreen")}
              onClick={() => setExpanded(`data:image/svg+xml;charset=utf-8,${encodeURIComponent(source())}`)}
            >
              <MaximizeIcon aria-hidden="true" />
            </Button>
          </TooltipTrigger>
          <TooltipContent>{msg("other.fullscreen")}</TooltipContent>
        </Tooltip>
      </TooltipProvider>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button type="button" variant="outline" size="icon-xs" aria-label={msg("other.diagramActions")}>
            <EllipsisIcon aria-hidden="true" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-max">
          <DropdownMenuItem onSelect={() => void perform("image")}><ImageIcon />{msg("other.copyAsImage")}</DropdownMenuItem>
          <DropdownMenuItem onSelect={() => void perform("raw")}><CopyIcon />{msg("other.copyRawContent")}</DropdownMenuItem>
          <DropdownMenuItem onSelect={() => void perform("svg")}><DownloadIcon />{msg("other.downloadAsSVG")}</DropdownMenuItem>
          <DropdownMenuItem onSelect={() => void perform("png")}><DownloadIcon />{msg("other.downloadAsPNG")}</DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      {expanded ? (
        <ImageLightbox
          images={[{ name: msg("other.diagram"), src: expanded }]}
          index={0}
          onIndexChange={() => {}}
          onClose={() => setExpanded(undefined)}
        />
      ) : null}
    </>
  );
}

/** Plain diagram for surfaces without snippet controls. */
export function MermaidDiagram({ text, children }: { text: string; children: ReactNode }) {
  const svg = useDiagram(text);
  if (svg === undefined) return <DiagramSkeleton />;
  return svg ? <DiagramView svg={svg} /> : children;
}
