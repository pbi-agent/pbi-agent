import { useEffect, useState } from "react";
import { usePanelRef } from "react-resizable-panels";

/** Side panel width (percent of the session area) while a panel is expanded. */
const EXPANDED_SIDE_PANEL_SIZE = "70%";

/**
 * Expand/restore state for a resizable side panel.
 *
 * Expanding stores the panel's previous size so the same control can restore
 * it. The expansion belongs to the panel that was visible at the time: it is
 * dropped once that panel closes, hides or is replaced, and a panel that stays
 * mounted for another view gets its previous size back.
 */
export function useExpandableSidePanel<T>(visiblePanel: T | null) {
  const panelRef = usePanelRef();
  const [expansion, setExpansion] = useState<
    { panel: T | null; restoreSize: number } | null
  >(null);
  // A new object per restore so switching panels twice still resizes.
  const [restore, setRestore] = useState<{ size: number } | null>(null);
  useEffect(() => {
    if (restore) panelRef.current?.resize(`${restore.size}%`);
  }, [restore, panelRef]);

  if (expansion !== null && expansion.panel !== visiblePanel) {
    setExpansion(null);
    if (visiblePanel !== null) {
      setRestore({ size: expansion.restoreSize });
    }
  }
  const expanded = expansion !== null && expansion.panel === visiblePanel;
  const toggle = () => {
    const handle = panelRef.current;
    if (expansion !== null) {
      setExpansion(null);
      setRestore({ size: expansion.restoreSize });
      return;
    }
    const restoreSize = handle?.getSize().asPercentage ?? 50;
    setExpansion({ panel: visiblePanel, restoreSize });
    handle?.resize(EXPANDED_SIDE_PANEL_SIZE);
  };

  return { panelRef, expanded, toggle };
}
