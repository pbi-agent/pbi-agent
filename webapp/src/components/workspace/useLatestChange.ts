import { useState } from "react";
import type { WorkspaceFileChange } from "../../types";

type Seen = { files: readonly WorkspaceFileChange[]; versions: ReadonlyMap<string, string>; latest: string | null };

function versionsOf(files: readonly WorkspaceFileChange[]) {
  return new Map(files.map((file) => [file.path, file.version]));
}

/** The file that was written to last while the changes were open, or null when there is no news. */
export function useLatestChange(files: readonly WorkspaceFileChange[]) {
  const [seen, setSeen] = useState<Seen>(() => ({ files, versions: versionsOf(files), latest: null }));
  if (files !== seen.files) {
    // Files known from the tree have no version yet, so theirs is not news either.
    const known = files.every((file) => file.version !== "") && [...seen.versions.values()].every((version) => version !== "");
    const written = known && seen.versions.size > 0
      ? files.findLast((file) => seen.versions.get(file.path) !== file.version)
      : undefined;
    setSeen({ files, versions: versionsOf(files), latest: written?.path ?? seen.latest });
  }
  return { latest: seen.latest, dismiss: () => setSeen((current) => ({ ...current, latest: null })) };
}
