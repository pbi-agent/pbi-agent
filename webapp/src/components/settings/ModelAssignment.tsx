import { useTranslation } from "react-i18next";
import { EMPTY_SELECT_VALUE, fromSelectValue, toSelectValue } from "../../lib/selectValues";
import type { ModelProfileView } from "../../types";
import { Alert, AlertDescription } from "../ui/alert";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../ui/select";
import { Switch } from "../ui/switch";
import { SettingsPanel } from "./settings-layout";

export type AssignmentProps = {
  id: string;
  title: string;
  description?: string;
  profiles: ModelProfileView[];
  profileId: string | null;
  extraOption?: { value: string; label: string };
};

export function ModelAssignment({
  id, title, description, profiles, profileId, extraOption, enabled, onToggle,
  onChange, saving, error, children,
}: AssignmentProps & {
  enabled?: boolean;
  onToggle?: (value: boolean) => void;
  onChange: (value: string | null) => void;
  saving: boolean;
  error: string | null;
  children?: React.ReactNode;
}) {
  const { t: msg } = useTranslation("ui");
  const selector = enabled !== false && (
    <Select
      value={toSelectValue(profileId ?? "")}
      disabled={saving}
      onValueChange={(value) => onChange(fromSelectValue(value) || null)}
    >
      <SelectTrigger aria-label={msg("settings.modelProfile", { value0: title })} className="w-full min-w-0 sm:ml-auto sm:w-64 sm:shrink-0">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value={EMPTY_SELECT_VALUE}>{msg("settings.currentModel")}</SelectItem>
        {profiles.map((profile) => (
          <SelectItem key={profile.id} value={profile.id}>
            {profile.name} ({profile.provider.name})
          </SelectItem>
        ))}
        {extraOption && <SelectItem value={extraOption.value}>{extraOption.label}</SelectItem>}
      </SelectContent>
    </Select>
  );
  return (
    <SettingsPanel
      id={id}
      title={title}
      data-settings-active-control
      actions={onToggle ? (
        <Switch aria-label={title} checked={enabled} disabled={saving} onCheckedChange={onToggle} />
      ) : selector}
    >
      {(description || onToggle) && (
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          {description && <p className="text-sm text-muted-foreground">{description}</p>}
          {onToggle && selector}
        </div>
      )}
      {enabled !== false && children}
      {error && <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert>}
    </SettingsPanel>
  );
}
