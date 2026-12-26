/** Marks the workspace panel, wherever it is on screen. */
export const PANEL_ATTRIBUTE = "data-workspace-panel";
/** Marks the edge that resizes it. */
export const DIVIDER_ATTRIBUTE = "data-workspace-divider";

export function isInWorkspacePanel(target: EventTarget | null): boolean {
  return target instanceof Element && target.closest(`[${PANEL_ATTRIBUTE}], [${DIVIDER_ATTRIBUTE}]`) !== null;
}

/** Focuses part of the panel, unless the user is already somewhere inside it. */
export function claimFocus(element: HTMLElement | null): void {
  if (!element) return;
  const active = document.activeElement;
  // A view that just went to the background still holds the focus for a moment.
  const inside = isInWorkspacePanel(active) && !active?.hasAttribute(PANEL_ATTRIBUTE) && !active?.closest("[hidden]");
  if (!inside) element.focus({ preventScroll: true });
}
