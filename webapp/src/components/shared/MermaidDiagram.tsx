import { useEffect, useId, useState, type ReactNode, type Ref, type RefObject } from "react";
import { MaximizeIcon } from "lucide-react";
import { ImageLightbox } from "../session/ImageLightbox";
import { Button } from "../ui/button";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "../ui/tooltip";
import { DownloadShortcut } from "./DownloadShortcut";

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

/** Renders Mermaid source to SVG; undefined while pending, invalid or `null`. */
export function useDiagram(text: string | null): string | undefined {
  const id = useId();
  const [diagram, setDiagram] = useState<{ text: string; svg: string }>();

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
        // Missing chunk or incomplete/invalid Mermaid: keep the original fence.
      });
    }, 100);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [id, text]);

  return diagram?.text === text ? diagram?.svg : undefined;
}

export function DiagramView({ svg, ref }: { svg: string; ref?: Ref<HTMLDivElement> }) {
  return (
    <div
      ref={ref}
      className="mermaid-diagram overflow-x-auto bg-background p-3"
      dangerouslySetInnerHTML={{ __html: svg }}
    />
  );
}

/** Download and fullscreen controls for the diagram rendered in `container`. */
export function DiagramActions({ svg, container }: { svg: string; container: RefObject<HTMLDivElement | null> }) {
  const [expanded, setExpanded] = useState<string>();
  const source = () => {
    const element = container.current?.querySelector("svg");
    return element ? standaloneSvg(element) : svg;
  };
  return (
    <>
      <DownloadShortcut
        ariaLabel="Download diagram"
        size="icon-xs"
        file={() => ({ name: "diagram.svg", content: source(), type: "image/svg+xml" })}
      />
      <TooltipProvider>
        <Tooltip>
          <TooltipTrigger asChild>
            <Button
              type="button"
              variant="outline"
              size="icon-xs"
              aria-label="View diagram fullscreen"
              onClick={() => setExpanded(`data:image/svg+xml;charset=utf-8,${encodeURIComponent(source())}`)}
            >
              <MaximizeIcon aria-hidden="true" />
            </Button>
          </TooltipTrigger>
          <TooltipContent>Fullscreen</TooltipContent>
        </Tooltip>
      </TooltipProvider>
      {expanded ? (
        <ImageLightbox
          images={[{ name: "Diagram", src: expanded }]}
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
  return svg ? <DiagramView svg={svg} /> : children;
}
