import { useEffect, useState, type RefObject } from "react";

/** Width of an element in steps, so that dragging a divider does not render on every pixel. */
export function useElementWidth(ref: RefObject<Element | null>, step = 40): number {
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => {
      setWidth(Math.floor(entry.contentRect.width / step) * step);
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, [ref, step]);
  return width;
}
