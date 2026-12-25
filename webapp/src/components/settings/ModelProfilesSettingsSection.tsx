import { EditIcon, PlusIcon, Trash2Icon } from "lucide-react";
import type { ModelProfileView, ProviderView } from "../../types";
import { EMPTY_SELECT_VALUE, fromSelectValueNullable, toSelectValue } from "../../lib/selectValues";
import { EmptyState } from "../shared/EmptyState";
import { Button } from "../ui/button";
import {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "../ui/card";
import { SettingsList, SettingsPanel, SettingsSection } from "./settings-layout";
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
  return (allowedTools ?? CORE_TOOLS).join(", ") || "No built-ins";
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
  const r = profile.resolved_runtime;
  const runtimeParts: string[] = [r.model];
  if (r.reasoning_effort && r.reasoning_effort !== "none") {
    runtimeParts.push(`${r.reasoning_effort} reasoning`);
  }
  if (profile.reasoning_mode) {
    runtimeParts.push(`${profile.reasoning_mode} mode`);
  }
  if (r.service_tier) {
    runtimeParts.push(`${r.service_tier} tier`);
  }

  return (
    <Card size="sm" className="relative" data-model-profile-card>
      <CardHeader>
        <CardTitle className="wrap-anywhere">{profile.name}</CardTitle>
        <CardDescription className="wrap-anywhere">
          <span className="flex flex-wrap gap-x-4 gap-y-0.5">
            {[profile.provider.name, ...runtimeParts].map((part, index) => (
              <span key={index}>{part}</span>
            ))}
          </span>
        </CardDescription>
        <CardAction>
          <div className="flex flex-wrap items-center gap-1">
            <Button type="button" variant="ghost" size="sm" className="after:absolute after:inset-0 after:cursor-pointer active:not-aria-[haspopup]:translate-none" onClick={onEdit}>
              <EditIcon data-icon="inline-start" />
              Edit
            </Button>
            <Button type="button" variant="destructive" size="sm" className="relative" onClick={onDelete}>
              <Trash2Icon data-icon="inline-start" />
              Delete
            </Button>
          </div>
        </CardAction>
      </CardHeader>
      <CardContent>
        <div className="flex flex-wrap gap-1">
          <span className="text-xs wrap-anywhere text-muted-foreground">
            Tools: {toolVisibilityLabel(profile.allowed_tools)}
          </span>
        </div>
      </CardContent>
    </Card>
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
  const addProfileButton = (
    <Button
      type="button"
      variant={profiles.length === 0 && providers.length > 0 ? "default" : "ghost"}
      size="sm"
      onClick={onCreate}
      disabled={providers.length === 0}
    >
      <PlusIcon data-icon="inline-start" />
      Add Profile
    </Button>
  );

  return (
    <SettingsSection>
      <SettingsPanel
        title="Model Profiles"
        actions={
          providers.length === 0 ? (
            <Tooltip>
              <TooltipTrigger asChild>
                <span className="inline-flex">{addProfileButton}</span>
              </TooltipTrigger>
              <TooltipContent>Add an LLM provider first</TooltipContent>
            </Tooltip>
          ) : (
            profiles.length > 0 && addProfileButton
          )
        }
      >
        <div className="flex flex-col gap-2" data-settings-active-control>
          <span className="text-sm font-medium">Active default</span>
          <Select
            value={toSelectValue(activeProfileId)}
            onValueChange={(value) =>
              onSetActiveProfile(fromSelectValueNullable(value))
            }
          >
            <SelectTrigger aria-label="Active default profile" className="w-full max-w-md">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={EMPTY_SELECT_VALUE}>No default</SelectItem>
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
            title="No profiles configured"
            description={
              providers.length
                ? "A profile saves the model, reasoning and tools the agent uses."
                : "Add an LLM provider first."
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
