import { useTranslation } from "react-i18next";
import { useCallback, useContext, useRef, useState, type KeyboardEvent } from "react";
import { cn } from "@/lib/utils";
import { workspaceImageUrl } from "../../api";
import { ImageLightbox } from "./ImageLightbox";
import { WorkspaceRootContext } from "./workspaceFileLinks";

export type ToolImage = { key: string; path: string; uploadId?: string };

function imageUrl(folder: string | null, { path, uploadId }: ToolImage) {
  return uploadId ? `/api/uploads/${encodeURIComponent(uploadId)}` : workspaceImageUrl(folder, path);
}

export function ToolImageGallery({ images, className }: { images: ToolImage[]; className?: string }) {
  const { t: msg } = useTranslation("ui");
  const folder = useContext(WorkspaceRootContext);
  const [active, setActive] = useState(0);
  const [fullscreen, setFullscreen] = useState<number | null>(null);
  const thumbRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const count = images.length;
  const current = Math.min(active, Math.max(0, count - 1));

  const focusIndex = useCallback((index: number) => {
    const next = (index + count) % count;
    setActive(next);
    const el = thumbRefs.current[next];
    el?.focus();
    el?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
  }, [count]);

  const handleKeyDown = useCallback((event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "ArrowRight") {
      event.preventDefault();
      focusIndex(current + 1);
    } else if (event.key === "ArrowLeft") {
      event.preventDefault();
      focusIndex(current - 1);
    }
  }, [current, focusIndex]);

  if (count === 0) return null;

  return (
    <div className={cn("flex min-w-0 flex-col gap-1", className)} data-tool-image-gallery>
      <div
        role="listbox"
        aria-label={msg("session.inspectedImages", { value0: count })}
        aria-orientation="horizontal"
        className="-mx-1 flex snap-x overflow-x-auto pb-1"
        onKeyDown={handleKeyDown}
      >
        {images.map((image, index) => (
          <div key={image.key} className="w-1/5 min-w-24 shrink-0 snap-start px-1">
          <button
            ref={(el) => { thumbRefs.current[index] = el; }}
            type="button"
            role="option"
            aria-selected={index === current}
            tabIndex={index === current ? 0 : -1}
            title={image.path}
            className={cn(
              "flex w-full flex-col gap-1 rounded-md border border-border bg-background p-1 text-left outline-none transition-colors hover:border-primary/70 focus-visible:border-primary focus-visible:ring-2 focus-visible:ring-ring/50",
              index === current && "border-primary/40",
            )}
            onFocus={() => setActive(index)}
            onClick={() => { setActive(index); setFullscreen(index); }}
          >
            <img
              src={imageUrl(folder, image)}
              alt={image.path}
              loading="lazy"
              className="aspect-square w-full rounded-sm bg-muted object-cover"
            />
            <span className="block truncate text-xs text-muted-foreground">{baseName(image.path)}</span>
          </button>
          </div>
        ))}
      </div>
      {fullscreen !== null ? (
        <ImageLightbox
          images={images.map((image) => ({ name: image.path, src: imageUrl(folder, image) }))}
          index={fullscreen}
          onIndexChange={(next) => { setFullscreen(next); setActive(next); }}
          onClose={() => { setFullscreen(null); }}
        />
      ) : null}
    </div>
  );
}

function baseName(value: string) {
  const parts = value.replace(/[\\/]+$/, "").split(/[\\/]/);
  return parts[parts.length - 1] || value;
}
