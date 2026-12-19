import { useEffect, useId, useState, type ReactNode } from "react";

export function MermaidDiagram({ text, children }: { text: string; children: ReactNode }) {
  const id = useId();
  const [diagram, setDiagram] = useState<{ text: string; svg: string }>();

  useEffect(() => {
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

  if (diagram?.text !== text) return children;
  return (
    <div
      className="mermaid-diagram overflow-x-auto bg-background p-3"
      dangerouslySetInnerHTML={{ __html: diagram.svg }}
    />
  );
}
