import { useTranslation } from "react-i18next";
import { createContext, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { EXPLORER_WIDTH, usePanelPreferences } from "./panelPreferences";

/** Width of the panel, or 0 before it is known. */
export const PanelWidth = createContext(0);

/** Two columns fit from here on. */
export const COLUMNS_WIDTH = 560;
/** Wide enough for a list that nobody asked for. */
export const ROOMY_WIDTH = 1_080;

const KEY_STEP = 16;

function clampWidth(width: number) {
  return Math.min(EXPLORER_WIDTH.max, Math.max(EXPLORER_WIDTH.min, Math.round(width)));
}

/**
 * A list next to what it opens. The list has its own width, which can be
 * dragged, and slides away to the side. In a narrow panel it covers the page instead.
 */
export function PanelSplit({ label, nav, open, covering, children }: {
  /** Name of the list. */
  label: string;
  nav: ReactNode;
  open: boolean;
  covering: boolean;
  children: ReactNode;
}) {
  const { t: msg } = useTranslation("ui");
  const width = usePanelPreferences((state) => state.explorerWidth);
  const setPreferences = usePanelPreferences((state) => state.set);
  const drag = useRef<{ x: number; width: number } | null>(null);
  const [dragged, setDragged] = useState<number | null>(null);
  const shown = dragged ?? width;

  function startDrag(event: PointerEvent<HTMLDivElement>) {
    if (event.button !== 0) return;
    drag.current = { x: event.clientX, width };
    event.currentTarget.setPointerCapture(event.pointerId);
    setDragged(width);
  }

  function endDrag() {
    if (!drag.current) return;
    drag.current = null;
    setPreferences({ explorerWidth: shown });
    setDragged(null);
  }

  function handleKey(event: KeyboardEvent) {
    const step = event.key === "ArrowLeft" ? -KEY_STEP : event.key === "ArrowRight" ? KEY_STEP : 0;
    if (!step) return;
    event.preventDefault();
    setPreferences({ explorerWidth: clampWidth(width + step) });
  }

  return (
    <div
      data-slot="panel-split"
      data-nav={open ? "open" : "closed"}
      data-covering={covering || undefined}
      data-dragging={dragged === null ? undefined : ""}
      style={{ "--nav-width": `${shown}px` } as CSSProperties}
    >
      <div data-slot="panel-nav" role="region" aria-label={label} inert={!open}>
        <div data-slot="panel-nav-content">{nav}</div>
      </div>
      {covering ? null : (
        <div
          data-slot="panel-divider"
          role="separator"
          tabIndex={open ? 0 : -1}
          aria-label={msg("workspace.resize", { value0: label.toLowerCase() })}
          aria-orientation="vertical"
          aria-valuemin={EXPLORER_WIDTH.min}
          aria-valuemax={EXPLORER_WIDTH.max}
          aria-valuenow={shown}
          title={msg("workspace.dragToResizeDoubleClickToReset")}
          onPointerDown={startDrag}
          onPointerMove={(event) => {
            if (drag.current) setDragged(clampWidth(drag.current.width + event.clientX - drag.current.x));
          }}
          onPointerUp={endDrag}
          onLostPointerCapture={endDrag}
          onDoubleClick={() => setPreferences({ explorerWidth: EXPLORER_WIDTH.default })}
          onKeyDown={handleKey}
        />
      )}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col" inert={covering && open}>{children}</div>
    </div>
  );
}
