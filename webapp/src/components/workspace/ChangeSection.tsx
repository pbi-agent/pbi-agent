import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import {
  ChevronRightIcon, FoldVerticalIcon, SquareArrowOutUpRightIcon, SquareCheckIcon, SquareIcon, Undo2Icon, UnfoldVerticalIcon,
} from "lucide-react";
import { memo, useState, type CSSProperties, type ReactNode, type RefObject } from "react";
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
  /** The commit these changes belong to, or null while they are not committed. */
  commit: string | null;
  /** Not part of the next commit. */
  out: boolean;
  open: boolean;
  viewed: boolean;
  split: boolean;
  /** The file being read. */
  current: boolean;
  scrollerRef: RefObject<HTMLElement | null>;
  onOpenChange: (file: WorkspaceFileChange, open: boolean) => void;
  onViewedChange: (file: WorkspaceFileChange, viewed: boolean) => void;
  onShowFile: (path: string) => void;
  onOutChange: (file: WorkspaceFileChange, out: boolean) => void;
  onDiscard: (file: WorkspaceFileChange) => void;
};

function Note({ children }: { children: ReactNode }) {
  return <p data-slot="change-note" className="px-4 py-3 text-xs text-muted-foreground">{children}</p>;
}

function SectionBody({ file, workspaceKey, version, commit, split, lens }: Pick<SectionProps, "file" | "workspaceKey" | "version" | "commit" | "split"> & { lens: CodeLens }) {
  const { t: msg } = useTranslation("ui");
  const [ref, near] = useNearViewport();
  const media = workspaceMediaKind(file.path);
  const content = useWorkspaceFile({
    workspaceKey, path: file.path, status: file.status, version, commit, enabled: near, changesOnly: true,
  });
  const lines = Math.min(MAX_GUESS, changeSize(file) ? changeSize(file) + 6 : GUESSED_LINES);
  if (media && !content.diff) {
    if (commit !== null) return <Note>{msg("workspace.imagesAreOnlyShownAsTheyAre")}</Note>;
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
        aria-label={msg("workspace.loading", { value0: file.path })}
        style={{ "--lines": lines } as CSSProperties}
      />
    );
  }
  if (!content.diff || !content.changed) {
    const note = file.status === "R" ? msg("workspace.renamedWithoutChanges") : content.error ?? msg("workspace.noLinesChanged");
    return <Note>{note}</Note>;
  }
  return (
    <CodeView path={file.path} diff={content.diff} lens={content.complete ? lens : "diff"} split={split} language={languageForPath(file.path)} />
  );
}

type TitleProps = Pick<
  SectionProps,
  "file" | "commit" | "out" | "open" | "viewed" | "current" | "onOpenChange" | "onViewedChange" | "onShowFile" | "onOutChange" | "onDiscard"
> & {
  lens: CodeLens;
  onToggleLens: () => void;
};

/** What can be done with one file, next to its name. */
function FileActions({ file, commit, onShowFile, onDiscard }: Pick<TitleProps, "file" | "commit" | "onShowFile" | "onDiscard">) {
  const { t: msg } = useTranslation("ui");
  const { name } = splitPath(file.path);
  return (
    <span className="mr-auto flex shrink-0 items-center opacity-0 transition-opacity group-hover/title:opacity-100 focus-within:opacity-100">
      <CopyShortcut text={file.path} ariaLabel={msg("workspace.copyPathOf", { value0: name })} size="icon-xs" variant="ghost" />
      {file.status === "D" ? null : (
        <PanelAction icon={SquareArrowOutUpRightIcon} label={msg("workspace.openInFiles", { value0: name })} hint={msg("workspace.openInFilesAction")} side="bottom" onClick={() => onShowFile(file.path)} />
      )}
      {commit === null ? (
        <PanelAction icon={Undo2Icon} label={msg("workspace.discardTheChangesIn", { value0: name })} hint={msg("workspace.discardZBringsItBack")} side="bottom" onClick={() => onDiscard(file)} />
      ) : null}
    </span>
  );
}

const CAUTION = {
  get secret() { return msg("workspace.thisFileMayHoldPasswordsOrKeys"); },
  get large() { return msg("workspace.thisFileIsVeryLarge"); },
} as const;

/** Says that a file stays out of the commit, and takes it back in. */
function LeftOut({ file, onOutChange }: Pick<TitleProps, "file" | "onOutChange">) {
  const { t: msg } = useTranslation("ui");
  return (
    <PanelAction
      label={msg("workspace.commitToo", { value0: splitPath(file.path).name })}
      hint={msg("workspace.clickToCommitItToo", { value0: file.caution ? `${CAUTION[file.caution]} ` : "" })}
      shortcut="X"
      side="bottom"
      onClick={() => onOutChange(file, false)}
    >
      <span className="text-(--color-warning)">{msg("workspace.leftOut")}</span>
    </PanelAction>
  );
}

function SectionTitle({
  file, commit, out, open, viewed, current, lens, onToggleLens, onOpenChange, onViewedChange, onShowFile, onOutChange, onDiscard,
}: TitleProps) {
  const { t: msg } = useTranslation("ui");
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
        aria-label={`${open ? msg("workspace.fold") : msg("workspace.unfold")} ${file.path}`}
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
      <FileActions file={file} commit={commit} onShowFile={onShowFile} onDiscard={onDiscard} />
      {out ? <LeftOut file={file} onOutChange={onOutChange} /> : null}
      <LineCounts added={file.additions} removed={file.deletions} />
      <GitStatus status={file.status} className="px-1" />
      {open && text ? (
        <PanelAction
          icon={whole ? FoldVerticalIcon : UnfoldVerticalIcon}
          label={whole ? msg("workspace.showOnlyTheChangesIn", { value0: name }) : msg("workspace.showAllOf", { value0: name })}
          hint={whole ? msg("workspace.showOnlyTheChanges") : msg("workspace.showTheWholeFile")}
          shortcut="D"
          side="bottom"
          data-lens-toggle=""
          aria-pressed={whole}
          onClick={onToggleLens}
        />
      ) : null}
      {commit === null ? (
        <PanelAction
          icon={viewed ? SquareCheckIcon : SquareIcon}
          label={viewed ? msg("workspace.markAsNotViewed", { value0: name }) : msg("workspace.markAsViewed", { value0: name })}
          hint={viewed ? msg("workspace.viewedOpensAgainOnceTheFileChanges") : msg("workspace.markViewedAction")}
          shortcut="V"
          side="bottom"
          aria-pressed={viewed}
          disabled={file.version === ""}
          onClick={() => onViewedChange(file, !viewed)}
        >
          <span className="hidden @lg/panel:inline">{msg("workspace.viewed")}</span>
        </PanelAction>
      ) : null}
    </header>
  );
}

/** One changed file. Its title stays in view for as long as its changes do. */
export const ChangeSection = memo(function ChangeSection({
  file, workspaceKey, version, commit, open, split, scrollerRef, ...title
}: SectionProps) {
  const [lens, setLens] = useState<CodeLens>("diff");
  return (
    <section data-file-section={file.path} aria-label={file.path} className="border-b">
      <SectionTitle
        file={file}
        commit={commit}
        open={open}
        lens={lens}
        onToggleLens={() => {
          holdInPlace(scrollerRef.current, readingPlace(scrollerRef.current));
          setLens(lens === "full" ? "diff" : "full");
        }}
        {...title}
      />
      <Reveal open={open}>
        <SectionBody file={file} workspaceKey={workspaceKey} version={version} commit={commit} split={split} lens={lens} />
      </Reveal>
    </section>
  );
});
