import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import { EditIcon, MoreHorizontalIcon, PlusIcon, Trash2Icon } from "lucide-react";
import type { ModelProfileView, ProviderView } from "../../types";
import { EMPTY_SELECT_VALUE, fromSelectValueNullable, toSelectValue } from "../../lib/selectValues";
import { EmptyState } from "../shared/EmptyState";
import { Button } from "../ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "../ui/dropdown-menu";
import { SettingsList, SettingsPanel, SettingsRow, SettingsRowDetails, SettingsSection } from "./settings-layout";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../ui/select";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";
import { CORE_TOOLS } from "./builtinTools";

function toolVisibilityLabel(allowedTools: string[] | null): string {
  return (allowedTools ?? CORE_TOOLS).join(", ") || msg("settings.noBuiltIns");
}

function ProfileCard({
  profile,
  onEdit,
  onDelete,
}: {
  profile: ModelProfileView;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  const r = profile.resolved_runtime;
  const runtimeParts: string[] = [r.model];
  if (r.reasoning_effort && r.reasoning_effort !== "none") {
    runtimeParts.push(msg("settings.reasoning", { value0: r.reasoning_effort }));
  }
  if (profile.reasoning_mode) {
    runtimeParts.push(msg("settings.mode", { value0: profile.reasoning_mode }));
  }
  if (r.service_tier) {
    runtimeParts.push(msg("settings.tier", { value0: r.service_tier }));
  }

  return (
    <SettingsRow
      data-model-profile-card
      title={profile.name}
      openLabel={msg("common.edit", { value0: profile.name })}
      onOpen={onEdit}
      actions={
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              aria-label={msg("settings.openActionsForProfile", { value0: profile.name })}
            >
              <MoreHorizontalIcon />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <DropdownMenuItem onClick={onEdit}>
              <EditIcon />
              {msg("common.editAction")}
            </DropdownMenuItem>
            <DropdownMenuItem variant="destructive" onClick={onDelete}>
              <Trash2Icon />
              {msg("common.delete")}
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      }
    >
      <SettingsRowDetails items={[profile.provider.name, ...runtimeParts]} />
      <SettingsRowDetails items={[msg("settings.tools", { value0: toolVisibilityLabel(profile.allowed_tools) })]} />
    </SettingsRow>
  );
}

export function ModelProfilesSettingsSection({
  profiles,
  providers,
  activeProfileId,
  onSetActiveProfile,
  onCreate,
  onEdit,
  onDelete,
}: {
  profiles: ModelProfileView[];
  providers: ProviderView[];
  activeProfileId: string | null;
  onSetActiveProfile: (profileId: string | null) => void;
  onCreate: () => void;
  onEdit: (profile: ModelProfileView) => void;
  onDelete: (profile: ModelProfileView) => void;
}) {
  const { t: msg } = useTranslation("ui");
  const addProfileButton = (
    <Button
      type="button"
      variant={profiles.length === 0 && providers.length > 0 ? "default" : "ghost"}
      size="sm"
      onClick={onCreate}
      disabled={providers.length === 0}
    >
      <PlusIcon data-icon="inline-start" />
      {msg("settings.addProfile")}
    </Button>
  );

  return (
    <SettingsSection>
      <SettingsPanel
        title={msg("settings.modelProfiles")}
        actions={
          providers.length === 0 ? (
            <Tooltip>
              <TooltipTrigger asChild>
                <span className="inline-flex">{addProfileButton}</span>
              </TooltipTrigger>
              <TooltipContent>{msg("settings.addAnLLMProviderFirst")}</TooltipContent>
            </Tooltip>
          ) : (
            profiles.length > 0 && addProfileButton
          )
        }
      >
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between" data-settings-active-control>
          <span className="text-sm font-medium">{msg("settings.activeDefault")}</span>
          <Select
            value={toSelectValue(activeProfileId)}
            onValueChange={(value) =>
              onSetActiveProfile(fromSelectValueNullable(value))
            }
          >
            <SelectTrigger aria-label={msg("settings.activeDefaultProfile")} className="w-full min-w-0 sm:w-64">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={EMPTY_SELECT_VALUE}>{msg("settings.noDefault")}</SelectItem>
              {profiles.map((profile) => (
                <SelectItem key={profile.id} value={profile.id}>
                  {profile.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        {profiles.length === 0 ? (
          <EmptyState
            title={msg("settings.noProfilesConfigured")}
            description={
              providers.length
                ? msg("settings.aProfileSavesTheModelReasoningAnd")
                : msg("settings.missingProviderHint")
            }
            action={providers.length > 0 && addProfileButton}
          />
        ) : (
          <SettingsList>
            {profiles.map((profile) => (
              <ProfileCard
                key={profile.id}
                profile={profile}
                onEdit={() => onEdit(profile)}
                onDelete={() => onDelete(profile)}
              />
            ))}
          </SettingsList>
        )}
      </SettingsPanel>
    </SettingsSection>
  );
}
