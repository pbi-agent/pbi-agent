import { useTranslation } from "react-i18next";
import { PersonalMemoryPanel } from "./PersonalMemoryPanel";
import { useState } from "react";
import { AlertTriangleIcon, InfoIcon } from "lucide-react";
import type { UserProfile } from "../../types";
import { Alert, AlertDescription } from "../ui/alert";
import { Button } from "../ui/button";
import {
  Field,
  FieldGroup,
  FieldLabel,
} from "../ui/field";
import { Input } from "../ui/input";
import { Separator } from "../ui/separator";
import { Textarea } from "../ui/textarea";
import { SettingsPanel, SettingsSection } from "./settings-layout";

const EMPTY_PROFILE: UserProfile = {
  preferred_name: "",
  role: "",
  about: "",
  preferences: "",
  instructions: "",
};

export function ProfileSettingsSection({
  profile,
  draft,
  onDraftChange,
  onSave,
}: {
  profile: UserProfile;
  draft: UserProfile;
  onDraftChange: (profile: UserProfile) => void;
  onSave: (profile: UserProfile) => Promise<void>;
}) {
  const { t: msg } = useTranslation("ui");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const dirty =
    draft.preferred_name !== profile.preferred_name ||
    draft.role !== profile.role ||
    draft.about !== profile.about ||
    draft.preferences !== profile.preferences ||
    draft.instructions !== profile.instructions;

  function updateField(field: keyof UserProfile, value: string) {
    onDraftChange({ ...draft, [field]: value });
  }

  async function handleSave() {
    setError(null);
    setSaving(true);
    try {
      await onSave(draft);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <SettingsSection>
      <Alert>
        <InfoIcon />
        <AlertDescription>
          {msg("settings.savedGloballyForEveryProjectProfileContent")}
        </AlertDescription>
      </Alert>

      <SettingsPanel title={msg("common.profile")}>
          <FieldGroup>
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <Field>
                <FieldLabel htmlFor="profile-preferred-name">
                  {msg("settings.preferredName")}
                </FieldLabel>
                <Input
                  id="profile-preferred-name"
                  value={draft.preferred_name}
                  maxLength={200}
                  disabled={saving}
                  onChange={(event) =>
                    updateField("preferred_name", event.target.value)
                  }
                  placeholder="Ada"
                />
              </Field>

              <Field>
                <FieldLabel htmlFor="profile-role">{msg("settings.roleOrOccupation")}</FieldLabel>
                <Input
                  id="profile-role"
                  value={draft.role}
                  maxLength={500}
                  disabled={saving}
                  onChange={(event) => updateField("role", event.target.value)}
                  placeholder={msg("settings.staffSoftwareEngineer")}
                />
              </Field>
            </div>

            <Field>
              <FieldLabel htmlFor="profile-about">{msg("settings.aboutYou")}</FieldLabel>
              <Textarea
                id="profile-about"
                className="min-h-24"
                value={draft.about}
                maxLength={4_000}
                disabled={saving}
                onChange={(event) => updateField("about", event.target.value)}
                placeholder={msg("settings.iBuildDeveloperToolsAndMaintainPython")}
              />
            </Field>
          </FieldGroup>

          <Separator />

          <FieldGroup>
            <Field>
              <FieldLabel htmlFor="profile-preferences">{msg("settings.preferences")}</FieldLabel>
              <Textarea
                id="profile-preferences"
                className="min-h-24"
                value={draft.preferences}
                maxLength={8_000}
                disabled={saving}
                onChange={(event) =>
                  updateField("preferences", event.target.value)
                }
                placeholder={msg("settings.keepExplanationsConciseLeadWithTheOutcome")}
              />
            </Field>
          </FieldGroup>

          <Separator />

          <FieldGroup>
            <Field>
              <FieldLabel htmlFor="profile-global-instructions">
                {msg("settings.globalInstructions")}
              </FieldLabel>
              <Textarea
                id="profile-global-instructions"
                className="min-h-40"
                value={draft.instructions}
                maxLength={12_000}
                disabled={saving}
                onChange={(event) =>
                  updateField("instructions", event.target.value)
                }
                placeholder={msg("settings.alwaysPreserveExistingConventionsAskBeforeMaking")}
              />
            </Field>
          </FieldGroup>

          {error && (
            <Alert variant="destructive">
              <AlertTriangleIcon />
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}

          <div className="flex flex-wrap justify-end gap-2">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              data-settings-action-button
              onClick={() => onDraftChange(EMPTY_PROFILE)}
              disabled={saving || Object.values(draft).every((value) => !value)}
            >
              {msg("common.clear")}
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              data-settings-action-button
              onClick={() => void handleSave()}
              disabled={saving || !dirty}
            >
              {saving ? msg("common.saving") : msg("settings.saveChanges")}
            </Button>
          </div>
      </SettingsPanel>
      <PersonalMemoryPanel />
    </SettingsSection>
  );
}