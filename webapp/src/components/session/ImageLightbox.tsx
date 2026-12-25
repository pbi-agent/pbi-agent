import { ChevronLeftIcon, ChevronRightIcon, ZoomInIcon, ZoomOutIcon } from "lucide-react";
import { useLayoutEffect, useRef, useState, type CSSProperties, type KeyboardEvent } from "react";
import { Button } from "../ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "../ui/dialog";

const MAX_ZOOM = 4;

export function ImageLightbox({
  images,
  index,
  onIndexChange,
  onClose,
}: {
  images: { name: string; src: string }[];
  index: number;
  onIndexChange: (index: number) => void;
  onClose: () => void;
}) {
  const [zoom, updateZoom] = useState(1);
  const viewport = useRef<HTMLDivElement>(null);
  const imageButton = useRef<HTMLButtonElement>(null);
  const zoomIn = useRef<HTMLButtonElement>(null);
  const zoomOut = useRef<HTMLButtonElement>(null);
  const image = images[index];
  const count = images.length;

  useLayoutEffect(() => {
    const el = viewport.current;
    if (!el) return;
    el.scrollLeft = (el.scrollWidth - el.clientWidth) / 2;
    el.scrollTop = (el.scrollHeight - el.clientHeight) / 2;
  }, [zoom]);

  function setZoom(next: number) {
    // Move focus before disabling a control, otherwise Chromium drops it to body.
    if ((next === MAX_ZOOM && document.activeElement === zoomIn.current) ||
        (next === 1 && document.activeElement === zoomOut.current)) {
      imageButton.current?.focus({ preventScroll: true });
    }
    updateZoom(next);
  }

  function go(delta: number) {
    setZoom(1);
    onIndexChange((index + delta + count) % count);
  }

  function changeZoom(delta: number) {
    setZoom(Math.min(MAX_ZOOM, Math.max(1, zoom + delta)));
  }

  function handleKeyDown(event: KeyboardEvent) {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    switch (event.key) {
      case "ArrowLeft":
      case "ArrowRight":
        if (count < 2) return;
        go(event.key === "ArrowLeft" ? -1 : 1);
        break;
      case "+":
      case "=": changeZoom(0.5); break;
      case "-": changeZoom(-0.5); break;
      case "0": setZoom(1); break;
      default: return;
    }
    event.preventDefault();
  }

  if (!image) return null;
  return (
    <Dialog open onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogContent size="fullscreen" onKeyDown={handleKeyDown}>
        <DialogTitle>
          <span className="block truncate pr-9" title={image.name}>{image.name}</span>
        </DialogTitle>
        <DialogDescription>
          <span className="flex flex-wrap gap-x-4">
            {count > 1 && (
              <>
                <span>Image {index + 1} of {count}</span>
                <span>← → navigate</span>
              </>
            )}
            <span>+/− zoom</span>
            <span>0 fit</span>
          </span>
        </DialogDescription>
        <div ref={viewport} className="min-h-0 flex-1 overflow-auto overscroll-contain">
          <button
            ref={imageButton}
            type="button"
            aria-label={zoom === 1 ? "Enlarge image" : "Fit image"}
            className="block size-(--image-zoom) cursor-zoom-in data-[zoomed=true]:cursor-zoom-out"
            data-zoomed={zoom > 1}
            style={{ "--image-zoom": `${zoom * 100}%` } as CSSProperties}
            onClick={() => setZoom(zoom === 1 ? 2 : 1)}
          >
            <img src={image.src} alt={image.name} className="size-full object-contain" />
          </button>
        </div>
        <div className="flex items-center justify-center gap-1">
          {count > 1 && (
            <Button type="button" variant="secondary" size="icon" aria-label="Previous image" onClick={() => go(-1)}>
              <ChevronLeftIcon />
            </Button>
          )}
          <Button ref={zoomOut} type="button" variant="ghost" size="icon" aria-label="Zoom out" disabled={zoom === 1} onClick={() => changeZoom(-0.5)}>
            <ZoomOutIcon />
          </Button>
          <Button type="button" variant="ghost" className="w-16" aria-label="Reset zoom" onClick={() => setZoom(1)}>
            {zoom * 100}%
          </Button>
          <Button ref={zoomIn} type="button" variant="ghost" size="icon" aria-label="Zoom in" disabled={zoom === MAX_ZOOM} onClick={() => changeZoom(0.5)}>
            <ZoomInIcon />
          </Button>
          {count > 1 && (
            <Button type="button" variant="secondary" size="icon" aria-label="Next image" onClick={() => go(1)}>
              <ChevronRightIcon />
            </Button>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
