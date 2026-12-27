import { useTranslation } from "react-i18next";
import { countLabel } from "@/i18n/format";
import { ArrowDownIcon, ArrowUpIcon, Columns2Icon, PanelLeftIcon, Rows2Icon, WrapTextIcon } from "lucide-react";
import { useCallback, useContext, useEffect, useState, type RefObject } from "react";
import { languageForPath } from "@/lib/code-language";
import { SCROLLER_ATTRIBUTE } from "@/lib/nearViewport";
import type { GitFileStatus } from "../../types";
import { CopyShortcut } from "../shared/CopyShortcut";
import { MarkdownContent } from "../shared/MarkdownContent";
import { WorkspaceMediaPreview, workspaceMediaKind } from "../session/WorkspaceMediaPreview";
import { OpenWorkspaceFileLinkContext } from "../session/workspaceFileLinks";
import { Alert, AlertDescription } from "../ui/alert";
import { Segmented, SegmentedItem } from "../ui/segmented";
import { StatusLineGroup } from "../ui/status-line";
import { ChangeRail } from "./ChangeRail";
import type { LineRange } from "./CodeLines";
import { CodeView } from "./CodeView";
import { FileIcon, FolderPath, GitStatus, LineCounts } from "./FileParts";
import { KeysHelp } from "./KeysHelp";
import { LoadingLines, PanelAction, PanelStatus, PanelWell } from "./PanelParts";
import { lensOptions, pickLens, type DocumentLens, type LensOption } from "./documentLens";
import { splitPath } from "./fileTree";
import { holdInPlace, readingPlace } from "./holdInPlace";
import { languageLabel } from "./labels";
import { usePanelKeys } from "./panelKeys";
import { usePanelPreferences } from "./panelPreferences";
import { QUOTE_ATTRIBUTE } from "./quoteLines";
import { useLineComments } from "./useLineComments";
import { useSplit } from "./useSplit";
import { useStops } from "./useStops";
import { useWorkspaceFile, type WorkspaceFile } from "./useWorkspaceFile";

const FILE_KEYS = ["preview", "wrap", "list", "search", "full", "back"] as const;
const CHANGED_FILE_KEYS = ["change", "comment", "lens", "split", ...FILE_KEYS] as const;

export type OpenDocument = {
  path: string;
  lens: DocumentLens | null;
  lines: LineRange | null;
  /** Goes up with every opening, also of the same file. */
  revision: number;
};

/** Links in a document count from its own folder. */
function useDocumentLinks(path: string) {
  const open = useContext(OpenWorkspaceFileLinkContext);
  return useCallback((href: string) => {
    if (!open || href.startsWith("/") || /^[a-z][\w+.-]*:/i.test(href)) return open?.(href) ?? false;
    const [target, ...hash] = href.split("#");
    if (!target) return false;
    const parts = splitPath(path).folder.split("/").filter(Boolean).map(encodeURIComponent);
    for (const part of target.split("/")) {
      if (part === "..") parts.pop();
      else if (part && part !== ".") parts.push(part);
    }
    return open([parts.join("/"), ...hash].join("#"));
  }, [open, path]);
}

/** Settings such as `title: Guide` at the top of a Markdown file, which would read as a heading. */
const FRONT_MATTER = /^---\r?\n(?=[\w"'-]+\s*:)([\s\S]*?)\r?\n---[ \t]*(?:\r?\n|$)/;

function DocumentPreview({ path, text }: { path: string; text: string }) {
  const openLink = useDocumentLinks(path);
  const frontMatter = FRONT_MATTER.exec(text);
  return (
    <div
      {...{ [QUOTE_ATTRIBUTE]: path }}
      className="mx-auto w-full max-w-3xl px-6 py-5 text-sm leading-relaxed"
      onClick={(event) => {
        if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        const href = (event.target as Element).closest("a[href]")?.getAttribute("href");
        if (href && openLink(href)) event.preventDefault();
      }}
    >
      {frontMatter ? (
        <pre className="mb-5 border-b pb-4 font-mono text-xs wrap-anywhere whitespace-pre-wrap text-muted-foreground">{frontMatter[1]}</pre>
      ) : null}
      <MarkdownContent content={frontMatter ? text.slice(frontMatter[0].length) : text} copyable />
    </div>
  );
}

function DocumentBody({ document: { path, lines, revision }, file, lens, split }: {
  document: OpenDocument;
  file: WorkspaceFile;
  lens: DocumentLens;
  split: boolean;
}) {
  const { t: msg } = useTranslation("ui");
  const media = workspaceMediaKind(path);
  if (media && lens === "preview") return <WorkspaceMediaPreview key={`${path}:${revision}`} path={path} kind={media} />;
  if (file.pending) return <LoadingLines label={msg("workspace.loadingFile")} />;
  if (!file.diff) {
    return (
      <div className="p-3">
        <Alert><AlertDescription>{file.error ?? msg("common.thisFileCouldNotBeRead")}</AlertDescription></Alert>
      </div>
    );
  }
  if (lens === "preview") return <DocumentPreview path={path} text={file.text ?? ""} />;
  if (!file.diff.blocks.length) return <p className="px-6 py-4 text-xs text-muted-foreground">{msg("workspace.thisFileIsEmpty")}</p>;
  return <CodeView path={path} diff={file.diff} lens={lens} split={split} language={languageForPath(path)} target={lines} />;
}

function LensPicker({ options, lens, onChange }: {
  options: LensOption[];
  lens: DocumentLens;
  onChange: (lens: DocumentLens) => void;
}) {
  const { t: msg } = useTranslation("ui");
  if (options.length < 2) return null;
  return (
    <Segmented aria-label={msg("workspace.howToShowTheFile")} value={lens} onValueChange={onChange}>
      {options.map((option) => <SegmentedItem key={option.lens} value={option.lens}>{option.label}</SegmentedItem>)}
    </Segmented>
  );
}

function lineLabel(lines: LineRange | null): string {
  if (!lines) return "";
  return lines.end > lines.start ? `:${lines.start}-${lines.end}` : `:${lines.start}`;
}

function DocumentHeader({ document: { path, lines }, status, file, picker, onReveal }: {
  document: OpenDocument;
  status: GitFileStatus | null;
  file: WorkspaceFile;
  picker: React.ReactNode;
  onReveal: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  const { folder, name } = splitPath(path);
  return (
    <header className="group/document flex h-9 shrink-0 items-center gap-2 border-b pr-1.5 pl-3 text-xs">
      <FileIcon path={path} />
      <button
        type="button"
        title={msg("workspace.showInTheFileTree", { value0: path })}
        aria-label={msg("workspace.revealFile", { value0: path })}
        className="flex min-w-0 cursor-pointer items-baseline rounded-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
        onClick={onReveal}
      >
        <FolderPath path={folder} className="shrink text-muted-foreground" />
        <span className="shrink-0 font-medium text-foreground">{name}</span>
        <span className="shrink-0 text-primary tabular-nums">{lineLabel(lines)}</span>
      </button>
      {status ? <GitStatus status={status} /> : null}
      {file.changed ? <LineCounts added={file.diff?.added} removed={file.diff?.removed} /> : null}
      <span className="flex opacity-0 transition-opacity group-hover/document:opacity-100 focus-within:opacity-100">
        <CopyShortcut text={path} ariaLabel={msg("workspace.copyPath")} size="icon-xs" variant="ghost" />
      </span>
      <span className="ml-auto flex shrink-0 items-center">{picker}</span>
    </header>
  );
}

/** Lines kept in view above a stretch that does not fit on the screen. */
const TARGET_MARGIN = 88;

/** A short stretch goes to the middle of the page, a long one starts near the top. */
function showTarget(scroller: HTMLElement) {
  const lines = scroller.querySelectorAll("[data-target]");
  if (!lines.length) return;
  const { top, height } = scroller.getBoundingClientRect();
  const start = lines[0].getBoundingClientRect().top;
  const length = lines[lines.length - 1].getBoundingClientRect().bottom - start;
  scroller.scrollTop += start - top - Math.max(TARGET_MARGIN, (height - length) / 2);
}

function useTargetScroll(scrollerRef: RefObject<HTMLElement | null>, lines: LineRange | null, revision: number, ready: boolean) {
  useEffect(() => {
    const scroller = scrollerRef.current;
    if (!ready || !scroller) return;
    if (lines) showTarget(scroller);
    else scroller.scrollTop = 0;
  }, [lines, ready, revision, scrollerRef]);
}

/** Which of its looks a file has right now, and how to switch between them. */
function useDocumentView({ document, status, file, scrollerRef }: {
  document: OpenDocument;
  status: GitFileStatus | null;
  file: WorkspaceFile;
  scrollerRef: RefObject<HTMLDivElement | null>;
}) {
  const { path, revision, lines } = document;
  const wrap = usePanelPreferences((state) => state.wrap);
  const setPreferences = usePanelPreferences((state) => state.set);
  const [chosen, setChosen] = useState<{ revision: number; lens: DocumentLens } | null>(null);

  const options = lensOptions(path, { status, changed: file.changed, complete: file.complete });
  const lens = pickLens(options, chosen?.revision === revision ? chosen.lens : document.lens, lines !== null);
  const has = (next: DocumentLens) => options.some((option) => option.lens === next);
  const splitting = useSplit(scrollerRef, file.changed && lens !== "preview");

  const setLens = (next: DocumentLens) => {
    if (next === lens || !has(next)) return;
    // Folds open and close around what is being read.
    if (next !== "preview" && lens !== "preview") holdInPlace(scrollerRef.current, readingPlace(scrollerRef.current));
    setChosen({ revision, lens: next });
  };
  return {
    options, lens, setLens, wrap, ...splitting,
    toggleWrap: () => setPreferences({ wrap: !wrap }),
    toggleDiff: () => setLens(lens === "diff" ? "full" : "diff"),
    togglePreview: () => setLens(lens !== "preview" ? "preview" : has("diff") ? "diff" : "full"),
  };
}

type DocumentView = ReturnType<typeof useDocumentView>;

function DocumentStatus({ path, file, view, stops, navOpen, onToggleNav }: {
  path: string;
  file: WorkspaceFile;
  view: DocumentView;
  stops: Pick<ReturnType<typeof useStops>, "count" | "current" | "step">;
  navOpen: boolean;
  onToggleNav: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  const { count, current, step } = stops;
  const language = languageLabel(path);
  const lines = file.diff && file.complete ? file.diff.newLines.length : 0;
  return (
    <PanelStatus>
      <StatusLineGroup aria-label={msg("common.file")}>
        <PanelAction icon={PanelLeftIcon} label={navOpen ? msg("workspace.hideFiles") : msg("workspace.showFiles")} shortcut="E" aria-pressed={navOpen} onClick={onToggleNav} />
        <span className="flex min-w-0 gap-3 px-2">
          {language ? <span className="hidden truncate @md/panel:inline">{language}</span> : null}
          {lines ? <span className="shrink-0 tabular-nums">{countLabel(lines, "line")}</span> : null}
        </span>
      </StatusLineGroup>
      <StatusLineGroup aria-label={msg("workspace.viewOptions")}>
        {count > 0 && view.lens !== "preview" ? (
          <>
            <span className="px-1 whitespace-nowrap tabular-nums" aria-live="polite">
              {current < 0 ? countLabel(count, "change") : msg("workspace.changeOf", { value0: current + 1, value1: count })}
            </span>
            <PanelAction icon={ArrowUpIcon} label={msg("workspace.previousChange")} shortcut="K" onClick={() => step(-1)} />
            <PanelAction icon={ArrowDownIcon} label={msg("workspace.nextChange")} shortcut="J" onClick={() => step(1)} />
          </>
        ) : null}
        {view.canSplit ? (
          <PanelAction
            icon={view.split ? Rows2Icon : Columns2Icon}
            label={view.split ? msg("workspace.showInOneColumn") : msg("workspace.showSideBySide")}
            shortcut="S"
            onClick={view.toggleSplit}
          />
        ) : null}
        {view.lens === "preview" ? null : (
          <PanelAction icon={WrapTextIcon} label={msg("workspace.wrapLongLines")} shortcut="W" aria-pressed={view.wrap} onClick={view.toggleWrap} />
        )}
        <KeysHelp topics={file.changed ? CHANGED_FILE_KEYS : FILE_KEYS} />
      </StatusLineGroup>
    </PanelStatus>
  );
}

export function FileDocument({ document, workspaceKey, status, version, navOpen, onToggleNav, scrollerRef }: {
  document: OpenDocument;
  workspaceKey: string | null;
  status: GitFileStatus | null;
  version: string | null;
  navOpen: boolean;
  onToggleNav: () => void;
  scrollerRef: RefObject<HTMLDivElement | null>;
}) {
  const { t: msg } = useTranslation("ui");
  const { path, lines, revision } = document;
  const file = useWorkspaceFile({ workspaceKey, path, status, version });
  const view = useDocumentView({ document, status, file, scrollerRef });
  const stops = useStops(scrollerRef);
  const comment = useLineComments(scrollerRef);
  useTargetScroll(scrollerRef, lines, revision, file.diff !== null);
  usePanelKeys({
    j: () => stops.step(1),
    k: () => stops.step(-1),
    c: () => comment(stops.currentElement()),
    d: view.toggleDiff,
    p: view.togglePreview,
    s: view.toggleSplit,
    w: view.toggleWrap,
  });

  return (
    <>
      <PanelWell>
        <section aria-label={msg("workspace.filePreview")} className="flex min-h-0 flex-1 flex-col">
          <DocumentHeader
            document={document}
            status={status}
            file={file}
            picker={<LensPicker options={view.options} lens={view.lens} onChange={view.setLens} />}
            onReveal={() => {
              if (!navOpen) onToggleNav();
            }}
          />
          <div className="relative flex min-h-0 flex-1 flex-col">
            <div
              ref={scrollerRef}
              {...{ [SCROLLER_ATTRIBUTE]: "" }}
              data-document-path={path}
              data-wrap={view.wrap || view.lens === "preview" ? undefined : "off"}
              tabIndex={0}
              className="scrollbar-stable min-h-0 flex-1 overflow-auto outline-none"
            >
              <div data-slot="document-page" key={path} className="flex min-h-full flex-col">
                <DocumentBody document={document} file={file} lens={view.lens} split={view.split} />
              </div>
            </div>
            {view.lens === "preview" ? null : <ChangeRail stops={stops.stops} current={stops.current} onJump={stops.jumpTo} />}
          </div>
        </section>
      </PanelWell>
      <DocumentStatus path={path} file={file} view={view} stops={stops} navOpen={navOpen} onToggleNav={onToggleNav} />
    </>
  );
}
