import { useTranslation } from "react-i18next";
import { LaptopIcon } from "lucide-react";
import { useState } from "react";
import { WorktreeIcon } from "../WorktreeIcon";
import { Alert, AlertDescription } from "../ui/alert";
import { Segmented, SegmentedItem } from "../ui/segmented";
import { SettingsPanel, SettingsSection } from "./settings-layout";

/** What a new session starts with. */
export function NewSessionsSection({ inWorktree, onSave }: {
  inWorktree: boolean;
  onSave: (inWorktree: boolean) => Promise<void>;
}) {
  const { t: msg } = useTranslation("ui");
  const [saving, setSaving] = useState<boolean | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function choose(next: boolean) {
    setSaving(next);
    setError(null);
    try {
      await onSave(next);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : msg("settings.thisCouldNotBeSaved"));
    } finally {
      setSaving(null);
    }
  }

  return (
    <SettingsSection>
      <SettingsPanel
        title={msg("settings.newSessions")}
        description={msg("settings.whereANewSessionWorksYouCan")}
      >
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between" data-settings-active-control>
          <div>
            <p className="text-sm font-medium">{msg("settings.workIn")}</p>
            <p className="text-xs text-muted-foreground">
              {msg("settings.aGitWorktreeIsACopyOf")}
            </p>
          </div>
          <Segmented
            aria-label={msg("settings.workIn")}
            className="self-start sm:self-auto"
            value={saving ?? inWorktree ? "worktree" : "project"}
            onValueChange={(value) => void choose(value === "worktree")}
          >
            <SegmentedItem value="project" disabled={saving !== null}><LaptopIcon aria-hidden="true" />{msg("common.projectFolder")}</SegmentedItem>
            <SegmentedItem value="worktree" disabled={saving !== null}><WorktreeIcon aria-hidden="true" />{msg("settings.gitWorktree")}</SegmentedItem>
          </Segmented>
        </div>
        {error ? <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert> : null}
      </SettingsPanel>
    </SettingsSection>
  );
}
