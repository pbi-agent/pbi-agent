import { useTranslation } from "react-i18next";
import { useEffect, useState } from "react";
import type { ModelProfileView } from "../../types";
import { EMPTY_SELECT_VALUE, fromSelectValue, toSelectValue } from "../../lib/selectValues";
import { Alert, AlertDescription } from "../ui/alert";
import { SettingsPanel, SettingsSection } from "./settings-layout";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../ui/select";

/** Picks the model for a small task that runs outside of the chat. */
export function TaskModelSection({
  id,
  title,
  description,
  profiles,
  profileId,
  extraOption,
  onSave,
}: {
  id: string;
  title: string;
  description: string;
  profiles: ModelProfileView[];
  /** A profile, the value of `extraOption`, or null for the current model. */
  profileId: string | null;
  extraOption?: { value: string; label: string };
  onSave: (profileId: string | null) => Promise<void>;
}) {
  const { t: msg } = useTranslation("ui");
  const [selectedProfileId, setSelectedProfileId] = useState(profileId ?? "");
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setSelectedProfileId(profileId ?? "");
    setError(null);
  }, [profileId]);

  async function handleProfileChange(nextProfileId: string) {
    setSelectedProfileId(nextProfileId);
    setIsSaving(true);
    setError(null);
    try {
      await onSave(nextProfileId || null);
    } catch (err) {
      setError((err as Error).message);
      setSelectedProfileId(profileId ?? "");
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <SettingsSection>
      <SettingsPanel
        title={title}
        description={description}
      >
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between" data-settings-active-control>
          <span className="text-sm font-medium">{msg("common.modelProfile")}</span>
          <Select
            value={toSelectValue(selectedProfileId)}
            disabled={isSaving}
            onValueChange={(value) =>
              void handleProfileChange(fromSelectValue(value))
            }
          >
            <SelectTrigger
              id={id}
              aria-label={msg("settings.modelProfile", { value0: title })}
              className="w-full min-w-0 sm:w-64"
            >
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={EMPTY_SELECT_VALUE}>{msg("settings.currentModel")}</SelectItem>
              {profiles.map((profile) => (
                <SelectItem key={profile.id} value={profile.id}>
                  {profile.name} ({profile.provider.name})
                </SelectItem>
              ))}
              {extraOption ? <SelectItem value={extraOption.value}>{extraOption.label}</SelectItem> : null}
            </SelectContent>
          </Select>
        </div>

        {error && (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}
      </SettingsPanel>
    </SettingsSection>
  );
}
