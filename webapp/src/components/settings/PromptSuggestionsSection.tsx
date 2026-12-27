import { useTranslation } from "react-i18next";
import { useState } from "react";
import { EMPTY_SELECT_VALUE, fromSelectValue, toSelectValue } from "../../lib/selectValues";
import type { ModelProfileView } from "../../types";
import { Alert, AlertDescription } from "../ui/alert";
import { Field, FieldContent, FieldDescription, FieldGroup, FieldLabel } from "../ui/field";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../ui/select";
import { Switch } from "../ui/switch";
import { SettingsPanel, SettingsSection } from "./settings-layout";

type Choice = { enabled: boolean; profileId: string | null };

export function PromptSuggestionsSection({ enabled, profileId, profiles, onSave }: Choice & {
  profiles: ModelProfileView[];
  onSave: (enabled: boolean, profileId: string | null) => Promise<void>;
}) {
  const { t: msg } = useTranslation("ui");
  const [saving, setSaving] = useState<Choice | null>(null);
  const [error, setError] = useState<string | null>(null);
  const shown = saving ?? { enabled, profileId };

  async function change(next: Choice) {
    setSaving(next);
    setError(null);
    try {
      await onSave(next.enabled, next.profileId);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : msg("settings.thisCouldNotBeSaved"));
    } finally {
      setSaving(null);
    }
  }

  return (
    <SettingsSection>
      <SettingsPanel
        title={msg("settings.promptSuggestions")}
        description={msg("settings.promptSuggestionsDescription")}
      >
        <FieldGroup>
          <Field orientation="horizontal">
            <FieldContent>
              <FieldLabel htmlFor="prompt-suggestions">{msg("settings.suggestNextMessage")}</FieldLabel>
              <FieldDescription>{msg("settings.suggestNextMessageCost")}</FieldDescription>
            </FieldContent>
            <Switch
              id="prompt-suggestions"
              checked={shown.enabled}
              disabled={saving !== null}
              onCheckedChange={(checked) => void change({ ...shown, enabled: checked })}
            />
          </Field>
          <Field orientation="responsive" data-disabled={shown.enabled ? undefined : true}>
            <FieldContent>
              <FieldLabel htmlFor="prompt-suggestions-profile">{msg("common.modelProfile")}</FieldLabel>
              <FieldDescription>{msg("settings.suggestNextMessageModel")}</FieldDescription>
            </FieldContent>
            <Select
              value={toSelectValue(shown.profileId ?? "")}
              disabled={saving !== null || !shown.enabled}
              onValueChange={(value) => void change({ ...shown, profileId: fromSelectValue(value) || null })}
            >
              <SelectTrigger id="prompt-suggestions-profile" className="w-full min-w-0 sm:w-64">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={EMPTY_SELECT_VALUE}>{msg("settings.modelOfTheSession")}</SelectItem>
                {profiles.map((profile) => (
                  <SelectItem key={profile.id} value={profile.id}>
                    {profile.name} ({profile.provider.name})
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
        </FieldGroup>
        {error ? <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert> : null}
      </SettingsPanel>
    </SettingsSection>
  );
}
