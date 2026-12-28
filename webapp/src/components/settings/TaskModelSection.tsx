import { useEffect, useState } from "react";
import { ModelAssignment, type AssignmentProps } from "./ModelAssignment";

export function TaskModelSection({ profileId, onSave, ...props }: AssignmentProps & {
  onSave: (profileId: string | null) => Promise<void>;
}) {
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
    <ModelAssignment
      {...props}
      profileId={selectedProfileId}
      saving={isSaving}
      error={error}
      onChange={(value) => void handleProfileChange(value ?? "")}
    />
  );
}
