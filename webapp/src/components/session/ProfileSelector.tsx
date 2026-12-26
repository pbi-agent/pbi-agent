import { CheckIcon, ChevronDownIcon, HistoryIcon, LayoutDashboardIcon, type LucideIcon } from "lucide-react";
import { useState } from "react";
import type { ModelProfileView } from "../../types";
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "../ui/dropdown-menu";
import { Kbd } from "../ui/kbd";
import { StatusLineItem } from "../ui/status-line";
import { altShiftShortcut, INTERACTIVE_SHORTCUT } from "./sessionShortcuts";
import type { useSessionPreferences } from "./useSessionPreferences";

export function resolveSavedProfileId(
  candidateId: string | null,
  modelProfiles: ModelProfileView[],
): string | null {
  return candidateId && modelProfiles.some((profile) => profile.id === candidateId)
    ? candidateId
    : null;
}

function profileLabel(modelProfiles: ModelProfileView[], selectedProfileId: string, isLoading: boolean) {
  if (modelProfiles.length === 0) return isLoading ? "Loading…" : "No profiles";
  const selected = modelProfiles.find((profile) => profile.id === selectedProfileId);
  return selected?.name ?? (selectedProfileId ? "Unavailable" : "Select profile");
}

function BehaviorItem({ icon: Icon, label, description, shortcut, checked, onCheckedChange }: {
  icon: LucideIcon;
  label: string;
  description: string;
  shortcut: { hint: string; keys: string };
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
}) {
  return (
    <DropdownMenuCheckboxItem
      checked={checked}
      onCheckedChange={onCheckedChange}
      // Both settings can be changed in one visit.
      onSelect={(event) => event.preventDefault()}
      aria-label={label}
      aria-keyshortcuts={shortcut.keys}
      className="items-start"
    >
      <span className="flex min-h-5 items-center"><Icon aria-hidden="true" /></span>
      <span className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="flex items-center justify-between gap-3">
          {label}
          <Kbd>{shortcut.hint}</Kbd>
        </span>
        <span className="text-xs text-muted-foreground">{description}</span>
      </span>
    </DropdownMenuCheckboxItem>
  );
}

/** How the agent runs: its model profile, plus the behavior settings for the next turn. */
export function ProfileSelector({
  selectedProfileId,
  modelProfiles,
  isLoading,
  disabled,
  onChange,
  behavior,
}: {
  selectedProfileId: string;
  modelProfiles: ModelProfileView[];
  isLoading: boolean;
  /** Blocks profile changes, e.g. during a run. Behavior stays editable. */
  disabled: boolean;
  onChange: (profileId: string) => void;
  /** Left out where nothing can be sent, such as sub-agent views. */
  behavior?: ReturnType<typeof useSessionPreferences>;
}) {
  const [isOpen, setIsOpen] = useState(false);
  const label = profileLabel(modelProfiles, selectedProfileId, isLoading);

  return (
    <DropdownMenu open={isOpen} onOpenChange={setIsOpen}>
      <DropdownMenuTrigger asChild>
        <StatusLineItem
          data-status-control="profile"
          data-crop="profile"
          className="shrink"
          disabled={disabled && !behavior}
          aria-label={`Model profile: ${label}`}
          aria-description={behavior
            ? `Interactive mode ${behavior.interactiveMode ? "on" : "off"}. Tool history ${behavior.includeToolHistory ? "on" : "off"}.`
            : undefined}
        >
          <span className="min-w-0 truncate text-left" title={label}>{label}</span>
          {behavior?.interactiveMode ? <LayoutDashboardIcon aria-hidden="true" data-behavior="interactive" data-drop="4" className="size-3 opacity-70" /> : null}
          {behavior?.includeToolHistory ? <HistoryIcon aria-hidden="true" data-behavior="tool-history" data-drop="4" className="size-3 opacity-70" /> : null}
          <ChevronDownIcon aria-hidden="true" data-drop="4" className="size-3 opacity-70" />
        </StatusLineItem>
      </DropdownMenuTrigger>

      <DropdownMenuContent
        data-profile-selector-content=""
        className="max-h-(--radix-dropdown-menu-content-available-height) w-max max-w-lg min-w-80 overflow-x-hidden overflow-y-auto"
        side="top"
        align="end"
      >
        <DropdownMenuGroup>
          <DropdownMenuLabel>Model profile</DropdownMenuLabel>
          {modelProfiles.map((profile) => {
            const isSelected = profile.id === selectedProfileId;
            return (
              <DropdownMenuItem
                key={profile.id}
                data-profile-option=""
                data-selected={isSelected ? "true" : undefined}
                className="group/profile w-full min-w-0 items-start"
                disabled={disabled}
                onClick={() => {
                  onChange(profile.id);
                  setIsOpen(false);
                }}
              >
                <span className="flex min-h-5 w-4 shrink-0 items-center justify-center">
                  {isSelected ? <CheckIcon aria-hidden="true" /> : null}
                </span>
                <span className="flex min-w-0 flex-1 flex-wrap items-baseline justify-between gap-x-6">
                  <span className="wrap-anywhere text-foreground">{profile.name}</span>
                  <span className="flex min-w-0 flex-wrap gap-x-2 text-xs wrap-anywhere text-muted-foreground">
                    <span>{profile.provider.name}</span>
                    {profile.model ? (
                      <span className="group-data-[selected=true]/profile:text-primary">{profile.model}</span>
                    ) : null}
                    {profile.reasoning_effort && profile.reasoning_effort !== "none" ? (
                      <span>{profile.reasoning_effort} reasoning</span>
                    ) : null}
                  </span>
                </span>
              </DropdownMenuItem>
            );
          })}
          {modelProfiles.length === 0 ? (
            <DropdownMenuItem disabled>{label}</DropdownMenuItem>
          ) : null}
        </DropdownMenuGroup>
        {behavior ? (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuGroup aria-label="Agent behavior">
              <BehaviorItem
                icon={LayoutDashboardIcon}
                label="Interactive mode"
                description="Let the agent answer with forms, charts and tables."
                shortcut={INTERACTIVE_SHORTCUT}
                checked={behavior.interactiveMode}
                onCheckedChange={behavior.setInteractiveMode}
              />
              <BehaviorItem
                icon={HistoryIcon}
                label="Tool history"
                description="Include earlier tool calls and results when a session continues."
                shortcut={altShiftShortcut("H")}
                checked={behavior.includeToolHistory}
                onCheckedChange={behavior.setIncludeToolHistory}
              />
            </DropdownMenuGroup>
          </>
        ) : null}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
