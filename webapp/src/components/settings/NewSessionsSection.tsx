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
  const [saving, setSaving] = useState<boolean | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function choose(next: boolean) {
    setSaving(next);
    setError(null);
    try {
      await onSave(next);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "This could not be saved.");
    } finally {
      setSaving(null);
    }
  }

  return (
    <SettingsSection>
      <SettingsPanel
        title="New sessions"
        description="Where a new session works. You can choose otherwise before you send the first message. In a folder without git, sessions always work in the project folder."
      >
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between" data-settings-active-control>
          <div>
            <p className="text-sm font-medium">Work in</p>
            <p className="text-xs text-muted-foreground">
              A git worktree is a copy of the project with files and a branch of its own, so sessions do not get in each other&apos;s way.
            </p>
          </div>
          <Segmented
            aria-label="Work in"
            className="self-start sm:self-auto"
            value={saving ?? inWorktree ? "worktree" : "project"}
            onValueChange={(value) => void choose(value === "worktree")}
          >
            <SegmentedItem value="project" disabled={saving !== null}><LaptopIcon aria-hidden="true" />Project folder</SegmentedItem>
            <SegmentedItem value="worktree" disabled={saving !== null}><WorktreeIcon aria-hidden="true" />Git worktree</SegmentedItem>
          </Segmented>
        </div>
        {error ? <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert> : null}
      </SettingsPanel>
    </SettingsSection>
  );
}
