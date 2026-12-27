import { useTranslation } from "react-i18next";
import { useLayoutEffect, useRef, useState } from "react";
import { PanelRightOpenIcon } from "lucide-react";
import type { PanelView } from "../session/useSessionPanels";
import { Button } from "../ui/button";
import { HoverCard, HoverCardContent, HoverCardTrigger } from "../ui/hover-card";
import { Kbd } from "../ui/kbd";
import { PANEL_VIEWS, panelShortcut } from "./panelViews";

/** Peek at the tabs without mounting a terminal or taking focus from the composer. */
export function WorkspaceToggle({ views, view, show }: {
  views: PanelView[];
  view: PanelView | null;
  show: (view: PanelView) => void;
}) {
  const { t: msg } = useTranslation("ui");
  const [lastView, setLastView] = useState<PanelView>("files");
  // Closing can put this trigger under a stationary pointer. Ignore that
  // entry, not a later re-entry, and never delay a click or keyboard focus.
  const previousView = useRef(view);
  const ignoreEntryUntil = useRef(0);
  useLayoutEffect(() => {
    if (previousView.current && !view) ignoreEntryUntil.current = performance.now() + 250;
    previousView.current = view;
  }, [view]);
  if (view) {
    if (view !== lastView) setLastView(view);
    return null;
  }
  const current = views.includes(lastView) ? lastView : "files";
  return (
    <HoverCard openDelay={0} closeDelay={150}>
      <HoverCardTrigger
        asChild
        onPointerEnter={(event) => {
          if (performance.now() < ignoreEntryUntil.current) event.preventDefault();
          ignoreEntryUntil.current = 0;
        }}
      >
        <Button
          type="button"
          variant="ghost"
          size="icon-sm"
          className="group/nav absolute top-1 right-1 z-20 size-10"
          aria-label={msg("workspace.openWorkspacePanel")}
          aria-expanded={false}
          aria-controls="workspace-panel"
          aria-keyshortcuts={panelShortcut(current).keys}
          onClick={() => show(current)}
        >
          <PanelRightOpenIcon aria-hidden="true" className="size-5 shrink-0 opacity-80 transition-opacity group-hover/nav:opacity-100" />
        </Button>
      </HoverCardTrigger>
      <HoverCardContent align="end" className="w-52">
        {views.map((view) => {
          const { icon: Icon, label } = PANEL_VIEWS[view];
          return (
            <Button key={view} type="button" variant={view === current ? "secondary" : "ghost"} size="sm" className="w-full justify-start" onClick={() => show(view)}>
              <Icon aria-hidden="true" />{label}<Kbd className="ml-auto">{panelShortcut(view).hint}</Kbd>
            </Button>
          );
        })}
      </HoverCardContent>
    </HoverCard>
  );
}
