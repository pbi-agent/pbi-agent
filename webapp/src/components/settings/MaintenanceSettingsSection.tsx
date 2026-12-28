import { useTranslation } from "react-i18next";
import { useEffect, useState } from "react";
import type { MaintenanceConfig } from "../../types";
import { Alert, AlertDescription } from "../ui/alert";
import { Button } from "../ui/button";
import { Field, FieldGroup, FieldLabel } from "../ui/field";
import { Input } from "../ui/input";
import { SettingsNote, SettingsPanel, SettingsSection } from "./settings-layout";

export function MaintenanceSettingsSection({
  maintenance,
  onSave,
}: {
  maintenance: MaintenanceConfig;
  onSave: (retentionDays: number) => Promise<void>;
}) {
  const { t: msg } = useTranslation("ui");
  const { t } = useTranslation("settings");
  const [retentionDays, setRetentionDays] = useState(String(maintenance.retention_days));
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setRetentionDays(String(maintenance.retention_days));
  }, [maintenance.retention_days]);

  async function handleSave() {
    const parsed = Number(retentionDays);
    if (!Number.isInteger(parsed) || parsed < 1) {
      setError(msg("settings.retentionDaysMustBeAWholeNumber"));
      return;
    }
    setError(null);
    setSaving(true);
    try {
      await onSave(parsed);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <SettingsSection>
      <SettingsPanel title={t("tabs.maintenance")}>
        <SettingsNote>{msg("settings.sessionsLogsTemporaryWebDataAndUnused")}</SettingsNote>
        <FieldGroup>
          <Field orientation="responsive" className="justify-between">
            <FieldLabel htmlFor="maintenance-retention-days">{msg("settings.retentionDays")}</FieldLabel>
            <Input
              id="maintenance-retention-days"
              type="number"
              min={1}
              className="max-w-40"
              value={retentionDays}
              onChange={(event) => setRetentionDays(event.target.value)}
            />
          </Field>
        </FieldGroup>
        {error && (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}
        <div className="flex justify-end">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            data-settings-action-button
            onClick={() => void handleSave()}
            disabled={saving}
          >
            {saving ? msg("common.saving") : msg("settings.saveChanges")}
          </Button>
        </div>
      </SettingsPanel>
    </SettingsSection>
  );
}
