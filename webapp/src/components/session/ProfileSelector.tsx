import { CheckIcon, ChevronDownIcon, CpuIcon } from "lucide-react";
import { useState } from "react";
import type { ModelProfileView } from "../../types";
import { Button } from "../ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "../ui/dropdown-menu";

export function resolveSavedProfileId(
  candidateId: string | null,
  modelProfiles: ModelProfileView[],
): string | null {
  return candidateId && modelProfiles.some((profile) => profile.id === candidateId)
    ? candidateId
    : null;
}

export function ProfileSelector({
  selectedProfileId,
  modelProfiles,
  isLoading,
  disabled,
  onChange,
}: {
  selectedProfileId: string;
  modelProfiles: ModelProfileView[];
  isLoading: boolean;
  disabled: boolean;
  onChange: (profileId: string) => void;
}) {
  const [isOpen, setIsOpen] = useState(false);

  const selectedProfile = modelProfiles.find((profile) => profile.id === selectedProfileId);
  const label = isLoading && modelProfiles.length === 0
    ? "Loading…"
    : modelProfiles.length === 0
      ? "No profiles"
      : selectedProfile
        ? selectedProfile.name
        : selectedProfileId
          ? "Unavailable"
          : "Select profile";

  return (
    <DropdownMenu open={isOpen} onOpenChange={setIsOpen}>
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          data-topbar-control="profile"
          className="max-w-xs min-w-0 shrink justify-start"
          disabled={disabled}
          aria-label={`Model profile: ${label}`}
        >
          <CpuIcon data-icon="inline-start" />
          <span className="min-w-0 truncate text-left">{label}</span>
          <ChevronDownIcon data-icon="inline-end" />
        </Button>
      </DropdownMenuTrigger>

      {modelProfiles.length > 0 ? (
        <DropdownMenuContent
          data-profile-selector-content=""
          className="max-h-96 w-max max-w-lg min-w-72 overflow-x-hidden overflow-y-auto"
          align="start"
        >
          <DropdownMenuGroup>
            {modelProfiles.map((profile) => {
              const isSelected = profile.id === selectedProfileId;
              return (
                <DropdownMenuItem
                  key={profile.id}
                  data-profile-option=""
                  data-selected={isSelected ? "true" : undefined}
                  className="group/profile w-full min-w-0 items-start"
                  onClick={() => {
                    onChange(profile.id);
                    setIsOpen(false);
                  }}
                >
                  <span className="flex min-h-5 w-4 shrink-0 items-center justify-center">
                    {isSelected ? <CheckIcon aria-hidden="true" /> : null}
                  </span>
                  <span className="flex min-w-0 flex-1 flex-col gap-0.5 text-xs whitespace-normal">
                    <span className="block font-semibold wrap-anywhere text-foreground">{profile.name}</span>
                    <span className="flex min-w-0 flex-wrap items-center gap-1 text-xs wrap-anywhere text-muted-foreground group-data-[selected=true]/profile:text-primary">
                      <span>{profile.provider.name}</span>
                      {profile.model ? (
                        <>
                          <span className="text-border select-none" aria-hidden="true">·</span>
                          <span>{profile.model}</span>
                        </>
                      ) : null}
                      {profile.reasoning_effort ? (
                        <>
                          <span className="text-border select-none" aria-hidden="true">·</span>
                          <span>{profile.reasoning_effort}</span>
                        </>
                      ) : null}
                    </span>
                  </span>
                </DropdownMenuItem>
              );
            })}
          </DropdownMenuGroup>
        </DropdownMenuContent>
      ) : null}
    </DropdownMenu>
  );
}
