import {
  ChevronRightIcon, FoldVerticalIcon, SquareArrowOutUpRightIcon, SquareCheckIcon, SquareIcon, UnfoldVerticalIcon,
} from "lucide-react";
import { memo, useState, type CSSProperties, type RefObject } from "react";
import { languageForPath } from "@/lib/code-language";
import { useNearViewport } from "@/lib/nearViewport";
import { cn } from "@/lib/utils";
import type { WorkspaceFileChange } from "../../types";
import { WorkspaceMediaPreview, workspaceMediaKind } from "../session/WorkspaceMediaPreview";
import { CopyShortcut } from "../shared/CopyShortcut";
import { Reveal } from "../ui/reveal";
import { CodeView, type CodeLens } from "./CodeView";
import { FileIcon, FolderPath, GitStatus, LineCounts } from "./FileParts";
import { PanelAction } from "./PanelParts";
import { changeSize } from "./changeGroups";
import { splitPath } from "./fileTree";
import { holdInPlace, readingPlace } from "./holdInPlace";
import { useWorkspaceFile } from "./useWorkspaceFile";

/** Lines that a change of unknown or huge size takes up until it is drawn. */
const GUESSED_LINES = 12;
const MAX_GUESS = 60;

type SectionProps = {
  file: WorkspaceFileChange;
  workspaceKey: string | null;
  version: string | null;
  open: boolean;
  viewed: boolean;
  split: boolean;
  /** The file being read. */
  current: boolean;
  scrollerRef: RefObject<HTMLElement | null>;
  onOpenChange: (file: WorkspaceFileChange, open: boolean) => void;
  onViewedChange: (file: WorkspaceFileChange, viewed: boolean) => void;
  onShowFile: (path: string) => void;
};

function SectionBody({ file, workspaceKey, version, split, lens }: Pick<SectionProps, "file" | "workspaceKey" | "version" | "split"> & { lens: CodeLens }) {
  const [ref, near] = useNearViewport();
  const media = workspaceMediaKind(file.path);
  const content = useWorkspaceFile({
    workspaceKey, path: file.path, status: file.status, version, enabled: near, changesOnly: true,
  });
  const lines = Math.min(MAX_GUESS, changeSize(file) ? changeSize(file) + 6 : GUESSED_LINES);
  if (media && !content.diff) {
    return <div data-slot="change-note" className="flex h-72 flex-col p-3"><WorkspaceMediaPreview path={file.path} kind={media} /></div>;
  }
  if (!near || content.pending) {
    // Still a stop on the way through all changes, so none is skipped before it was read.
    return (
      <div
        ref={ref}
        data-slot="change-placeholder"
        data-stop=""
        data-change="edited"
        aria-label={`Loading ${file.path}`}
        style={{ "--lines": lines } as CSSProperties}
      />
    );
  }
  if (!content.diff || !content.changed) {
    const note = file.status === "R" ? "Renamed without changes." : content.error ?? "No lines changed.";
    return <p data-slot="change-note" className="px-4 py-3 text-xs text-muted-foreground">{note}</p>;
  }
  return (
    <CodeView path={file.path} diff={content.diff} lens={content.complete ? lens : "diff"} split={split} language={languageForPath(file.path)} />
  );
}

type TitleProps = Pick<SectionProps, "file" | "open" | "viewed" | "current" | "onOpenChange" | "onViewedChange" | "onShowFile"> & {
  lens: CodeLens;
  onToggleLens: () => void;
};

function SectionTitle({ file, open, viewed, current, lens, onToggleLens, onOpenChange, onViewedChange, onShowFile }: TitleProps) {
  const { folder, name } = splitPath(file.path);
  const text = file.status !== "D" && workspaceMediaKind(file.path) === null;
  const whole = lens === "full";
  return (
    <header
      data-slot="change-title"
      data-current={current || undefined}
      className="group/title sticky top-0 z-2 flex h-9 cursor-pointer items-center gap-1 bg-background pr-1.5 pl-1.5 text-xs"
      onClick={(event) => {
        if (!(event.target as Element).closest("button")) onOpenChange(file, !open);
      }}
    >
      <button
        type="button"
        aria-expanded={open}
        aria-label={`${open ? "Fold" : "Unfold"} ${file.path}`}
        className="flex min-w-0 cursor-pointer items-center gap-2 rounded-md py-1 pr-1 text-left outline-none focus-visible:ring-2 focus-visible:ring-ring/60"
        onClick={() => onOpenChange(file, !open)}
      >
        <ChevronRightIcon
          aria-hidden="true"
          className={cn("size-3 shrink-0 text-muted-foreground transition-transform motion-reduce:transition-none", open && "rotate-90")}
        />
        <FileIcon path={file.path} />
        <span className={cn("shrink-0 font-medium", viewed && "text-muted-foreground")}>{name}</span>
        <FolderPath path={file.old_path ? `${folder} \u2190 ${file.old_path}` : folder} className="text-muted-foreground" />
      </button>
      <span className="mr-auto flex shrink-0 items-center opacity-0 transition-opacity group-hover/title:opacity-100 focus-within:opacity-100">
        <CopyShortcut text={file.path} ariaLabel={`Copy path of ${name}`} size="icon-xs" variant="ghost" />
        {file.status === "D" ? null : (
          <PanelAction icon={SquareArrowOutUpRightIcon} label={`Open ${name} in Files`} hint="Open in Files" side="bottom" onClick={() => onShowFile(file.path)} />
        )}
      </span>
      <LineCounts added={file.additions} removed={file.deletions} />
      <GitStatus status={file.status} className="px-1" />
      {open && text ? (
        <PanelAction
          icon={whole ? FoldVerticalIcon : UnfoldVerticalIcon}
          label={whole ? `Show only the changes in ${name}` : `Show all of ${name}`}
          hint={whole ? "Show only the changes" : "Show the whole file"}
          shortcut="D"
          side="bottom"
          data-lens-toggle=""
          aria-pressed={whole}
          onClick={onToggleLens}
        />
      ) : null}
      <PanelAction
        icon={viewed ? SquareCheckIcon : SquareIcon}
        label={viewed ? `Mark ${name} as not viewed` : `Mark ${name} as viewed`}
        hint={viewed ? "Viewed. Opens again once the file changes." : "Mark as viewed"}
        shortcut="V"
        side="bottom"
        aria-pressed={viewed}
        disabled={file.version === ""}
        onClick={() => onViewedChange(file, !viewed)}
      >
        <span className="hidden @lg/panel:inline">Viewed</span>
      </PanelAction>
    </header>
  );
}

/** One changed file. Its title stays in view for as long as its changes do. */
export const ChangeSection = memo(function ChangeSection({
  file, workspaceKey, version, open, split, scrollerRef, ...title
}: SectionProps) {
  const [lens, setLens] = useState<CodeLens>("diff");
  return (
    <section data-file-section={file.path} aria-label={file.path} className="border-b">
      <SectionTitle
        file={file}
        open={open}
        lens={lens}
        onToggleLens={() => {
          holdInPlace(scrollerRef.current, readingPlace(scrollerRef.current));
          setLens(lens === "full" ? "diff" : "full");
        }}
        {...title}
      />
      <Reveal open={open}>
        <SectionBody file={file} workspaceKey={workspaceKey} version={version} split={split} lens={lens} />
      </Reveal>
    </section>
  );
});
