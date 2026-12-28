import { useTranslation } from "react-i18next";
import { useState } from "react";
import { ModelAssignment, type AssignmentProps } from "./ModelAssignment";

type Choice = { enabled: boolean; profileId: string | null };

export function ToggleModelSection({
  enabled, profileId, onSave, ...props
}: Choice & AssignmentProps & {
  children?: React.ReactNode;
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
    <ModelAssignment
      {...props}
      {...shown}
      saving={saving !== null}
      error={error}
      onToggle={(checked) => void change({ ...shown, enabled: checked })}
      onChange={(value) => void change({ ...shown, profileId: value })}
    />
  );
}
