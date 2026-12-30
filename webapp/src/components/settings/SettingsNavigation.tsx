import { useTranslation } from "react-i18next";
import { useEffect, useRef, useState } from "react";
import {
  Bell, Boxes, Cable, ChevronDown, Database, Layers, MessagesSquare, Mic, Monitor,
  Plug, Search, SlidersHorizontal, UserRound, WandSparkles, type LucideIcon,
} from "lucide-react";
import type { SettingsTabId } from "../../hooks/useSettingsDialog";
import { cn } from "@/lib/utils";
import { InputGroup, InputGroupAddon, InputGroupInput } from "../ui/input-group";
import { Button } from "../ui/button";

export const extensionTabs = ["commands", "skills", "agents", "kits"] as const;

type Destination = SettingsTabId | "preferences" | "assignments" | "extensions";
type Item = { id: Destination; icon: LucideIcon; routes: readonly SettingsTabId[] };

// Keep existing URLs. The first route opens the group; search can target any child.
const SETTINGS_NAV_GROUPS: Array<{
  id: "general" | "models" | "project" | "system";
  items: Item[];
}> = [
  { id: "general", items: [
    { id: "profile", icon: UserRound, routes: ["profile"] },
    { id: "preferences", icon: SlidersHorizontal, routes: ["appearance", "new-sessions", "todo", "keep-awake"] },
    { id: "notifications", icon: Bell, routes: ["notifications"] },
  ] },
  { id: "models", items: [
    { id: "providers", icon: Plug, routes: ["providers"] },
    { id: "model-profiles", icon: Layers, routes: ["model-profiles"] },
    { id: "assignments", icon: WandSparkles, routes: ["prompt-enhancement", "prompt-suggestions", "titles", "commit-messages"] },
    { id: "speech", icon: Mic, routes: ["speech"] },
  ] },
  { id: "project", items: [
    { id: "extensions", icon: Boxes, routes: extensionTabs },
    { id: "hooks", icon: Cable, routes: ["hooks"] },
    { id: "channels", icon: MessagesSquare, routes: ["channels"] },
  ] },
  { id: "system", items: [
    { id: "computer", icon: Monitor, routes: ["computer"] },
    { id: "maintenance", icon: Database, routes: ["maintenance"] },
  ] },
];

const destinations = SETTINGS_NAV_GROUPS.flatMap((group) => group.items);
export const settingsRoutes = destinations.flatMap((item) => item.routes);

export function settingsDestination(tab: SettingsTabId) {
  return destinations.find((item) => item.routes.includes(tab))?.id ?? tab;
}

function normalizeSectionSearch(text: string) {
  return text.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "");
}

export function SettingsNavigation({ activeTab, onSelect }: {
  activeTab: SettingsTabId;
  onSelect: (tab: SettingsTabId) => void;
}) {
  const { t } = useTranslation("settings");
  const [query, setQuery] = useState("");
  const [expanded, setExpanded] = useState(false);
  const toggle = useRef<HTMLButtonElement>(null);
  const selected = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!query) selected.current?.scrollIntoView?.({ block: "nearest" });
  }, [activeTab, expanded, query]);
  const filter = normalizeSectionSearch(query.trim());
  const active = settingsDestination(activeTab);
  const groups = SETTINGS_NAV_GROUPS.map(({ id, items }) => {
    const label = t(`groups.${id}`);
    return {
      id,
      label,
      items: items.flatMap(({ id, icon, routes }) => {
        const name = t(`tabs.${id}`);
        const hints = id === "preferences" ? [t("language"), t("theme"), t("chatInput"), t("pasteLimit"), t("session.interactiveMode", { ns: "ui" }), t("session.toolHistory", { ns: "ui" })] : [];
        if (normalizeSectionSearch([label, name, ...hints].join(" ")).includes(filter)) {
          return [{ id, icon, label: name, route: routes[0] }];
        }
        return routes.filter((route) => {
          const title = t(`tabs.${route}`);
          return normalizeSectionSearch(route === "todo" ? `${title} ${t("trackSteps")}` : title).includes(filter);
        })
          .map((route) => ({ id: route, icon, label: t(`tabs.${route}`), route }));
      }),
    };
  }).filter((group) => group.items.length);
  const current = t(`tabs.${active}`);

  function select(tab: SettingsTabId) {
    onSelect(tab);
    setQuery("");
    if (expanded) {
      setExpanded(false);
      toggle.current?.focus();
    }
  }

  return (
    <aside aria-label={t("sections")} className="flex max-h-3/5 min-h-0 shrink-0 flex-col border-b bg-muted/40 md:max-h-none md:w-60 md:border-r md:border-b-0">
      <Button ref={toggle} aria-label={t("choose", { section: current })} variant="ghost" className="m-2 justify-between md:hidden" aria-expanded={expanded} aria-controls="settings-navigation" onClick={() => setExpanded(!expanded)}>
        {current}
        <ChevronDown className={cn(expanded && "rotate-180")} />
      </Button>
      <div id="settings-navigation" className={cn("min-h-0 flex-col md:flex", expanded ? "flex" : "hidden")}>
        <div className="relative mx-3 mb-2 md:mt-3">
          <InputGroup>
            <InputGroupAddon><Search aria-hidden /></InputGroupAddon>
            <InputGroupInput
              type="search"
              aria-label={t("filter")}
              placeholder={t("filter")}
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </InputGroup>
        </div>
        <nav className="min-h-0 divide-y overflow-y-auto overscroll-contain px-3 pb-2">
          {groups.length === 0 && <p role="status" className="p-2 text-sm text-muted-foreground">{t("empty")}</p>}
          {groups.map((group) => (
            <div className="py-2 first:pt-1" data-settings-nav-group key={group.id}>
              <div className="mb-1 px-2 text-xs font-semibold tracking-wider text-muted-foreground uppercase" data-settings-nav-group-label>
                {group.label}
              </div>
              {group.items.map(({ id, label, route, icon: Icon }) => (
                <button
                  key={route}
                  ref={(active === id || activeTab === id) ? selected : undefined}
                  type="button"
                  className="flex min-h-9 w-full items-center gap-2.5 rounded-md px-2 text-left text-sm transition-colors outline-none hover:bg-hover focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset aria-pressed:bg-foreground/10 aria-pressed:font-medium md:min-h-8"
                  aria-pressed={(active === id || activeTab === id)}
                  onClick={() => select(route)}
                >
                  <Icon aria-hidden className={cn("size-4 shrink-0", active !== id && activeTab !== id && "text-muted-foreground")} />
                  <span data-settings-nav-label>{label}</span>
                </button>
              ))}
            </div>
          ))}
        </nav>
      </div>
    </aside>
  );
}
