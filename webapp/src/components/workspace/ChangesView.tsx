import {
  ArrowDownIcon, ArrowUpIcon, CheckCheckIcon, Columns2Icon, FolderIcon as FolderGlyph, ListIcon, PencilLineIcon, Rows2Icon,
  WrapTextIcon,
} from "lucide-react";
import { useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { SCROLLER_ATTRIBUTE } from "@/lib/nearViewport";
import type { WorkspaceFileChange } from "../../types";
import type { useSessionWorkspace } from "../session/useSessionWorkspace";
import { OpenWorkspaceFileLinkContext, type WorkspaceFileReveal } from "../session/workspaceFileLinks";
import { Button } from "../ui/button";
import { CellMeter } from "../ui/cell-meter";
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "../ui/empty";
import { StatusLineGroup } from "../ui/status-line";
import { Tick, TickRail } from "../ui/tick-rail";
import { ChangeList } from "./ChangeList";
import { ChangeSection } from "./ChangeSection";
import { LineCounts } from "./FileParts";
import { KeysHelp } from "./KeysHelp";
import { PanelAction, PanelStatus, PanelWell } from "./PanelParts";
import { PanelSplit } from "./PanelSplit";
import { CROWDED_FOLDER, groupByFolder, opensByItself, totals, type ChangeGroup } from "./changeGroups";
import { claimFocus } from "./claimFocus";
import { splitPath } from "./fileTree";
import { plural } from "./labels";
import { usePanelKeys } from "./panelKeys";
import { usePanelPreferences } from "./panelPreferences";
import { useChangedFiles } from "./useChangedFiles";
import { useLatestChange } from "./useLatestChange";
import { useLineComments } from "./useLineComments";
import { useNavigator } from "./useNavigator";
import { useSectionInView } from "./useSectionInView";
import { useSplit } from "./useSplit";
import { useStops } from "./useStops";

const CHANGES_KEYS = ["change", "file", "comment", "viewed", "lens", "split", "wrap", "list", "full", "back"] as const;
const MIN_TICKS = 2;
const MAX_TICKS = 60;

function NoChanges() {
  return (
    <Empty>
      <EmptyHeader>
        <EmptyMedia variant="icon"><CheckCheckIcon /></EmptyMedia>
        <EmptyTitle>No changes</EmptyTitle>
        <EmptyDescription>Files edited since the last commit show up here, also while the agent is still working.</EmptyDescription>
      </EmptyHeader>
    </Empty>
  );
}

/** Folders full of changed files stay closed, and a link into one opens it. */
function useOpenFolders(groups: ChangeGroup[], revealed: string | null) {
  const [open, setOpen] = useState<{ folders: ReadonlySet<string>; revealed: string | null }>({ folders: new Set(), revealed: null });
  if (revealed !== open.revealed) {
    const folder = revealed === null ? null : splitPath(revealed).folder;
    setOpen({ folders: folder === null ? open.folders : new Set([...open.folders, folder]), revealed });
  }
  const toggle = useCallback((folder: string) => {
    setOpen((current) => {
      const folders = new Set(current.folders);
      if (!folders.delete(folder)) folders.add(folder);
      return { ...current, folders };
    });
  }, []);
  const shown = useMemo(
    () => groups.flatMap(({ folder, files }) => (files.length > CROWDED_FOLDER && !open.folders.has(folder) ? [] : files)),
    [groups, open.folders],
  );
  return { openFolders: open.folders, toggleFolder: toggle, shown };
}

function FileTicks({ files, current, isViewed, onPick }: {
  files: WorkspaceFileChange[];
  current: string | null;
  isViewed: (file: WorkspaceFileChange) => boolean;
  onPick: (path: string) => void;
}) {
  if (files.length < MIN_TICKS || files.length > MAX_TICKS) return null;
  return (
    <TickRail aria-label="Changed files" className="inset-y-12 right-0 z-3 flex">
      {files.map((file) => (
        <Tick
          key={file.path}
          size="sm"
          current={file.path === current}
          done={isViewed(file)}
          aria-label={`Go to ${file.path}`}
          onClick={() => onPick(file.path)}
          hint={<><span className="wrap-anywhere">{file.path}</span><LineCounts added={file.additions} removed={file.deletions} /></>}
        />
      ))}
    </TickRail>
  );
}

/** Tells that the agent wrote to a file somewhere else on the page, like new messages in the chat. */
function LatestChange({ path, onShow }: { path: string | null; onShow: (path: string) => void }) {
  if (path === null) return null;
  return (
    <div key={path} className="pointer-events-none absolute inset-x-0 bottom-3 z-3 flex animate-in justify-center fade-in slide-in-from-bottom-2 *:pointer-events-auto">
      <Button type="button" variant="secondary" size="pill" onClick={() => onShow(path)}>
        <PencilLineIcon aria-hidden="true" />
        {splitPath(path).name} just changed
      </Button>
    </div>
  );
}

type ChangedFiles = ReturnType<typeof useChangedFiles>;

/** Which files are folded: the user decides, and starts over for a file that changed again. */
function useFolds({ isViewed }: ChangedFiles) {
  const [folds, setFolds] = useState<Record<string, { version: string; open: boolean }>>({});
  const setOpen = useCallback((file: WorkspaceFileChange, open: boolean) => {
    setFolds((current) => ({ ...current, [file.path]: { version: file.version, open } }));
  }, []);
  const isOpen = (file: WorkspaceFileChange) => {
    const fold = folds[file.path];
    return fold?.version === file.version ? fold.open : !isViewed(file) && opensByItself(file);
  };
  return { isOpen, setOpen };
}

/** One function for good that runs the latest version, so files that stay the same are not drawn again. */
function useStable<Args extends unknown[]>(run: (...args: Args) => void): (...args: Args) => void {
  const latest = useRef(run);
  useEffect(() => {
    latest.current = run;
  });
  return useCallback((...args) => latest.current(...args), []);
}

/** A link names one file: unfold it and go there, as soon as it is listed. */
function useLinkedFile(target: WorkspaceFileReveal | null, shown: WorkspaceFileChange[], go: (file: WorkspaceFileChange) => void) {
  const [answered, setAnswered] = useState<WorkspaceFileReveal | null>(null);
  const file = target && target !== answered ? shown.find((item) => item.path === target.path) : undefined;
  const goThere = useStable(go);
  useEffect(() => {
    if (!file) return;
    const frame = requestAnimationFrame(() => {
      setAnswered(target);
      goThere(file);
    });
    return () => cancelAnimationFrame(frame);
  }, [file, goThere, target]);
}

function ViewOptions({ step, canSplit, split, toggleSplit, wrap, onToggleWrap }: ReturnType<typeof useSplit> & {
  step: (direction: 1 | -1) => void;
  wrap: boolean;
  onToggleWrap: () => void;
}) {
  return (
    <StatusLineGroup aria-label="View options">
      <PanelAction icon={ArrowUpIcon} label="Previous change" shortcut="K" onClick={() => step(-1)} />
      <PanelAction icon={ArrowDownIcon} label="Next change" shortcut="J" onClick={() => step(1)} />
      {canSplit ? (
        <PanelAction icon={split ? Rows2Icon : Columns2Icon} label={split ? "Show in one column" : "Show side by side"} shortcut="S" onClick={toggleSplit} />
      ) : null}
      <PanelAction icon={WrapTextIcon} label="Wrap long lines" shortcut="W" aria-pressed={wrap} onClick={onToggleWrap} />
      <KeysHelp topics={CHANGES_KEYS} />
    </StatusLineGroup>
  );
}

function ReviewSummary({ files, isViewed, navOpen, onToggleNav }: Pick<ChangedFiles, "files" | "isViewed"> & {
  navOpen: boolean;
  onToggleNav: () => void;
}) {
  const viewed = files.filter(isViewed).length;
  return (
    <StatusLineGroup aria-label="Changed files">
      <PanelAction icon={ListIcon} label={navOpen ? "Hide the list of files" : "Show the list of files"} shortcut="E" aria-pressed={navOpen} onClick={onToggleNav} />
      {files.length ? (
        <span className="flex items-center gap-2 px-2 tabular-nums">
          <span>{plural(files.length, "file")}</span>
          <LineCounts {...totals(files)} />
          <span className="ml-1 hidden items-center gap-1.5 @lg/panel:flex">
            <CellMeter percent={(viewed / files.length) * 100} tone={viewed === files.length ? "success" : "default"} />
            {viewed} viewed
          </span>
        </span>
      ) : null}
    </StatusLineGroup>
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

/** Every changed file in one scroll. */
export function ChangesView({ workspace, reveal }: {
  workspace: ReturnType<typeof useSessionWorkspace>;
  reveal: WorkspaceFileReveal | null;
}) {
  const { workspaceQueryKey } = workspace;
  const changes = useChangedFiles(workspace);
  const { files, version, isViewed, markViewed } = changes;
  const openLink = useContext(OpenWorkspaceFileLinkContext);
  const scrollerRef = useRef<HTMLDivElement>(null);
  const splitting = useSplit(scrollerRef, files.length > 0);
  const wrap = usePanelPreferences((state) => state.wrap);
  const setPreferences = usePanelPreferences((state) => state.set);

  const target = reveal?.mode === "diff" && reveal.workspaceKey === workspaceQueryKey ? reveal : null;
  const groups = useMemo(() => groupByFolder(files), [files]);
  const { openFolders, toggleFolder, shown } = useOpenFolders(groups, target?.path ?? null);
  const { isOpen, setOpen } = useFolds(changes);
  const { current, pass, scrollTo } = useSectionInView(scrollerRef, shown.length);
  const { step, currentElement } = useStops(scrollerRef);
  const comment = useLineComments(scrollerRef);
  const nav = useNavigator({ start: "roomy", empty: false });
  const news = useLatestChange(files);
  if (news.latest !== null && news.latest === current) news.dismiss();
  const index = Math.max(0, shown.findIndex((file) => file.path === current));

  useEffect(() => {
    claimFocus(scrollerRef.current);
  }, []);
  useLinkedFile(target, shown, (file) => {
    setOpen(file, true);
    scrollTo(file.path);
    claimFocus(scrollerRef.current);
  });

  const setViewed = useStable((file: WorkspaceFileChange, viewed: boolean) => {
    if (viewed) {
      const following = shown.slice(shown.indexOf(file) + 1);
      pass(file.path, (following.find((item) => !isViewed(item)) ?? following[0])?.path ?? null);
    }
    markViewed(file, viewed);
    setOpen(file, !viewed);
  });
  const showFile = useStable((path: string) => {
    openLink?.(path.split("/").map(encodeURIComponent).join("/"));
  });
  const stepFile = (direction: 1 | -1) => {
    // Before the first file was reached, the next one is the first.
    const next = shown[current === null ? 0 : index + direction];
    if (next) scrollTo(next.path);
  };
  const toggleWrap = () => setPreferences({ wrap: !wrap });

  usePanelKeys({
    j: () => step(1),
    k: () => step(-1),
    c: () => comment(currentElement()),
    "shift+j": () => stepFile(1),
    "shift+k": () => stepFile(-1),
    e: nav.toggle,
    s: splitting.toggleSplit,
    w: toggleWrap,
    v: () => {
      const file = shown[index];
      if (file) setViewed(file, !isViewed(file));
    },
    d: () => {
      const section = scrollerRef.current?.querySelectorAll<HTMLElement>("[data-file-section]")[index];
      section?.querySelector<HTMLElement>("[data-lens-toggle]")?.click();
    },
  });

  return (
    <PanelSplit
      label="Changed files"
      open={nav.open}
      covering={nav.covering}
      nav={(
        <ChangeList
          groups={groups}
          current={current}
          isViewed={isViewed}
          openFolders={openFolders}
          onToggleFolder={toggleFolder}
          onPick={(path) => {
            nav.picked();
            scrollTo(path);
          }}
        />
      )}
    >
      <PanelWell>
        <div
          ref={scrollerRef}
          {...{ [SCROLLER_ATTRIBUTE]: "" }}
          data-wrap={wrap ? undefined : "off"}
          tabIndex={0}
          role="region"
          aria-label="Changes"
          className="min-h-0 flex-1 overflow-auto outline-none"
        >
          <div className="flex min-h-full flex-col">
            {files.length === 0 ? <NoChanges /> : groups.map((group) => {
              const crowded = group.files.length > CROWDED_FOLDER;
              const open = !crowded || openFolders.has(group.folder);
              return (
                <div key={group.folder} role="group" aria-label={group.folder || "Workspace folder"}>
                  {crowded ? <CrowdedFolder group={group} open={open} onToggle={toggleFolder} /> : null}
                  {open ? group.files.map((file) => (
                    <ChangeSection
                      key={file.path}
                      file={file}
                      workspaceKey={workspaceQueryKey}
                      // Only a file that changed is read again.
                      version={file.version || version}
                      open={isOpen(file)}
                      viewed={isViewed(file)}
                      split={splitting.split}
                      current={file.path === current}
                      scrollerRef={scrollerRef}
                      onOpenChange={setOpen}
                      onViewedChange={setViewed}
                      onShowFile={showFile}
                    />
                  )) : null}
                </div>
              );
            })}
          </div>
        </div>
        <FileTicks files={shown} current={current} isViewed={isViewed} onPick={scrollTo} />
        <LatestChange
          path={news.latest}
          onShow={(path) => {
            news.dismiss();
            scrollTo(path);
          }}
        />
      </PanelWell>
      <PanelStatus>
        <ReviewSummary files={files} isViewed={isViewed} navOpen={nav.open} onToggleNav={nav.toggle} />
        {files.length ? (
          <ViewOptions step={step} {...splitting} wrap={wrap} onToggleWrap={toggleWrap} />
        ) : null}
      </PanelStatus>
    </PanelSplit>
  );
}
