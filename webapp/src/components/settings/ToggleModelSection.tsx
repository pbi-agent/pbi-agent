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

export function ToggleModelSection({
  id, title, description, label, toggleDescription, modelDescription,
  enabled, profileId, profiles, onSave, extraOption, children,
}: Choice & {
  id: string;
  title: string;
  description: string;
  label: string;
  toggleDescription: string;
  modelDescription: string;
  extraOption?: { value: string; label: string };
  children?: React.ReactNode;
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
      <SettingsPanel title={title} description={description}>
        <FieldGroup>
          <Field orientation="horizontal">
            <FieldContent>
              <FieldLabel htmlFor={id}>{label}</FieldLabel>
              <FieldDescription>{toggleDescription}</FieldDescription>
            </FieldContent>
            <Switch
              id={id}
              checked={shown.enabled}
              disabled={saving !== null}
              onCheckedChange={(checked) => void change({ ...shown, enabled: checked })}
            />
          </Field>
          <Field orientation="responsive" data-disabled={shown.enabled ? undefined : true}>
            <FieldContent>
              <FieldLabel htmlFor={`${id}-profile`}>{msg("common.modelProfile")}</FieldLabel>
              <FieldDescription>{modelDescription}</FieldDescription>
            </FieldContent>
            <Select
              value={toSelectValue(shown.profileId ?? "")}
              disabled={saving !== null || !shown.enabled}
              onValueChange={(value) => void change({ ...shown, profileId: fromSelectValue(value) || null })}
            >
              <SelectTrigger id={`${id}-profile`} className="w-full min-w-0 sm:w-64">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={EMPTY_SELECT_VALUE}>{msg("settings.modelOfTheSession")}</SelectItem>
                {profiles.map((profile) => (
                  <SelectItem key={profile.id} value={profile.id}>
                    {profile.name} ({profile.provider.name})
                  </SelectItem>
                ))}
                {extraOption && <SelectItem value={extraOption.value}>{extraOption.label}</SelectItem>}
              </SelectContent>
            </Select>
          </Field>
          {shown.enabled && children}
        </FieldGroup>
        {error ? <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert> : null}
      </SettingsPanel>
    </SettingsSection>
  );
}
