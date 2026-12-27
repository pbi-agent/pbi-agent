import { useTranslation } from "react-i18next";
import { ChevronLeftIcon, ChevronRightIcon, ZoomInIcon, ZoomOutIcon } from "lucide-react";
import { useLayoutEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type MouseEvent, type PointerEvent } from "react";
import { Button } from "../ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "../ui/dialog";

const MAX_ZOOM = 4;
// Smaller movements still count as a click.
const DRAG_THRESHOLD = 4;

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
  const { t: msg } = useTranslation("ui");
  const [zoom, updateZoom] = useState(1);
  const viewport = useRef<HTMLDivElement>(null);
  const imageButton = useRef<HTMLButtonElement>(null);
  const zoomIn = useRef<HTMLButtonElement>(null);
  const zoomOut = useRef<HTMLButtonElement>(null);
  const drag = useRef<{ x: number; y: number; left: number; top: number } | null>(null);
  const dragged = useRef(false);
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

  function startDrag(event: PointerEvent<HTMLButtonElement>) {
    dragged.current = false;
    const el = viewport.current;
    // Touch already pans through native scrolling.
    if (!el || zoom === 1 || event.button !== 0 || event.pointerType === "touch") return;
    drag.current = { x: event.clientX, y: event.clientY, left: el.scrollLeft, top: el.scrollTop };
    event.currentTarget.setPointerCapture(event.pointerId);
  }

  function moveDrag(event: PointerEvent) {
    const el = viewport.current;
    if (!el || !drag.current) return;
    const dx = event.clientX - drag.current.x;
    const dy = event.clientY - drag.current.y;
    if (!dragged.current && Math.hypot(dx, dy) < DRAG_THRESHOLD) return;
    dragged.current = true;
    el.scrollLeft = drag.current.left - dx;
    el.scrollTop = drag.current.top - dy;
  }

  function handleImageClick(event: MouseEvent) {
    // Releasing a drag also fires a click; keyboard clicks have no detail.
    if (dragged.current && event.detail > 0) return;
    setZoom(zoom === 1 ? 2 : 1);
  }

  function handleContextMenu(event: MouseEvent<HTMLButtonElement, globalThis.PointerEvent>) {
    // At fit size, and for a touch long press, keep the browser's image menu.
    if (zoom === 1 || event.nativeEvent.pointerType === "touch") return;
    event.preventDefault();
    changeZoom(-0.5);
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
                <span>Image {index + 1} {msg("common.of")} {count}</span>
                <span>{msg("session.navigate")}</span>
              </>
            )}
            <span>{msg("session.zoom")}</span>
            <span>{msg("session.n0Fit")}</span>
            {zoom > 1 && <><span>{msg("session.dragToMove")}</span><span>{msg("session.rightClickToZoomOut")}</span></>}
          </span>
        </DialogDescription>
        <div ref={viewport} className="min-h-0 flex-1 overflow-auto overscroll-contain">
          <button
            ref={imageButton}
            type="button"
            aria-label={zoom === 1 ? msg("session.enlargeImage") : msg("session.fitImage")}
            className="block size-(--image-zoom) cursor-zoom-in data-[zoomed=true]:cursor-grab data-[zoomed=true]:active:cursor-grabbing"
            data-zoomed={zoom > 1}
            style={{ "--image-zoom": `${zoom * 100}%` } as CSSProperties}
            onPointerDown={startDrag}
            onPointerMove={moveDrag}
            onLostPointerCapture={() => { drag.current = null; }}
            onClick={handleImageClick}
            onContextMenu={handleContextMenu}
          >
            <img src={image.src} alt={image.name} draggable={false} className="size-full object-contain" />
          </button>
        </div>
        <div className="flex items-center justify-center gap-1">
          {count > 1 && (
            <Button type="button" variant="secondary" size="icon" aria-label={msg("session.previousImage")} onClick={() => go(-1)}>
              <ChevronLeftIcon />
            </Button>
          )}
          <Button ref={zoomOut} type="button" variant="ghost" size="icon" aria-label={msg("session.zoomOut")} disabled={zoom === 1} onClick={() => changeZoom(-0.5)}>
            <ZoomOutIcon />
          </Button>
          <Button type="button" variant="ghost" className="w-16" aria-label={msg("session.resetZoom")} onClick={() => setZoom(1)}>
            {zoom * 100}%
          </Button>
          <Button ref={zoomIn} type="button" variant="ghost" size="icon" aria-label={msg("session.zoomIn")} disabled={zoom === MAX_ZOOM} onClick={() => changeZoom(0.5)}>
            <ZoomInIcon />
          </Button>
          {count > 1 && (
            <Button type="button" variant="secondary" size="icon" aria-label={msg("session.nextImage")} onClick={() => go(1)}>
              <ChevronRightIcon />
            </Button>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
