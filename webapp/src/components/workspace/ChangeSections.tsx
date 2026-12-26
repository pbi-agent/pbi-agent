import { CheckCheckIcon, FolderIcon as FolderGlyph } from "lucide-react";
import type { ComponentProps } from "react";
import type { WorkspaceFileChange } from "../../types";
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "../ui/empty";
import { ChangeSection } from "./ChangeSection";
import { LineCounts } from "./FileParts";
import { LoadingLines } from "./PanelParts";
import { CROWDED_FOLDER, totals, type ChangeGroup } from "./changeGroups";

/** Stands in for the files while there are none. */
export function NoFiles({ commit, loading, error }: { commit: boolean; loading: boolean; error: string | null }) {
  if (loading) return <LoadingLines label="Loading the commit" />;
  const text = commit
    ? error ?? "This commit changed no files in this folder."
    : "Files edited since the last commit show up here, also while the agent is still working.";
  return (
    <Empty>
      <EmptyHeader>
        <EmptyMedia variant="icon"><CheckCheckIcon /></EmptyMedia>
        <EmptyTitle>No changes</EmptyTitle>
        <EmptyDescription>{text}</EmptyDescription>
      </EmptyHeader>
    </Empty>
  );
}

function CrowdedFolder({ group, open, onToggle }: { group: ChangeGroup; open: boolean; onToggle: (folder: string) => void }) {
  return (
    <button
      type="button"
      data-slot="change-note"
      aria-expanded={open}
      className="flex h-9 w-full min-w-0 cursor-pointer items-center gap-2 border-b px-4 text-left text-xs text-muted-foreground outline-none hover:bg-hover/60 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/60 focus-visible:ring-inset"
      onClick={() => onToggle(group.folder)}
    >
      <FolderGlyph aria-hidden="true" className="size-4 shrink-0" />
      <span className="truncate">{group.folder}</span>
      <span className="ml-auto shrink-0">{open ? "Hide" : "Show"} {group.files.length} files</span>
      <LineCounts {...totals(group.files)} />
    </button>
  );
}

type SectionProps = ComponentProps<typeof ChangeSection>;
type Check = (file: WorkspaceFileChange) => boolean;

/** Every changed file with its lines, folder by folder. */
export function ChangeSections({ groups, openFolders, onToggleFolder, version, commit, current, isOut, isOpen, isViewed, ...section }: {
  groups: ChangeGroup[];
  /** Crowded folders that were opened. */
  openFolders: ReadonlySet<string>;
  onToggleFolder: (folder: string) => void;
  /** Path of the file being read. */
  current: string | null;
  isOut: Check;
  isOpen: Check;
  isViewed: Check;
} & Omit<SectionProps, "file" | "current" | "out" | "open" | "viewed">) {
  return groups.map((group) => {
    const crowded = group.files.length > CROWDED_FOLDER;
    const open = !crowded || openFolders.has(group.folder);
    return (
      <div key={group.folder} role="group" aria-label={group.folder || "Workspace folder"}>
        {crowded ? <CrowdedFolder group={group} open={open} onToggle={onToggleFolder} /> : null}
        {open ? group.files.map((file) => (
          <ChangeSection
            key={`${commit ?? ""}:${file.path}`}
            {...section}
            file={file}
            // Only a file that changed is read again.
            version={file.version || version}
            commit={commit}
            out={isOut(file)}
            open={isOpen(file)}
            viewed={isViewed(file)}
            current={file.path === current}
          />
        )) : null}
      </div>
    );
  });
}
