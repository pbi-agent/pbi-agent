import { useTranslation } from "react-i18next";
import { countLabel } from "@/i18n/format";
import {
  ArrowDownIcon, ArrowUpIcon, ChevronsDownUpIcon, ChevronsUpDownIcon, Columns2Icon, FolderTreeIcon, ListIcon, PencilLineIcon, Rows2Icon,
  WrapTextIcon,
} from "lucide-react";
import { useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from "react";
import { SCROLLER_ATTRIBUTE } from "@/lib/nearViewport";
import type { GitHistory, WorkspaceFileChange } from "../../types";
import type { useSessionWorkspace } from "../session/useSessionWorkspace";
import { OpenWorkspaceFileLinkContext, type WorkspaceFileReveal } from "../session/workspaceFileLinks";
import { Button } from "../ui/button";
import { CellMeter } from "../ui/cell-meter";
import { StatusLineGroup } from "../ui/status-line";
import { Tick, TickRail } from "../ui/tick-rail";
import { BranchSwitcher } from "./BranchSwitcher";
import { ChangeList } from "./ChangeList";
import { ChangeSections, NoFiles } from "./ChangeSections";
import { CommitDock } from "./CommitDock";
import { CommitHeader } from "./CommitHeader";
import { CommitList } from "./CommitList";
import { LineCounts } from "./FileParts";
import { KeysHelp } from "./KeysHelp";
import { PanelAction, PanelStatus, PanelWell } from "./PanelParts";
import { PanelSplit } from "./PanelSplit";
import { StartHistory } from "./StartHistory";
import { arrangeChanges, opensByItself, totals, type ChangeGroup } from "./changeGroups";
import { claimFocus } from "./claimFocus";
import { splitPath } from "./fileTree";
import { usePanelKeys, type PanelKeyMap } from "./panelKeys";
import { usePanelPreferences } from "./panelPreferences";
import { NO, useChangeSource } from "./useChangeSource";
import { useChangedFiles } from "./useChangedFiles";
import type { CommitDraft } from "./useCommitDraft";
import type { RequestWork } from "./useRequest";
import { useCommitting } from "./useCommitting";
import { useGitWork } from "./useGitWork";
import { useLatestChange } from "./useLatestChange";
import { useLineComments } from "./useLineComments";
import { useNavigator } from "./useNavigator";
import { useSectionInView } from "./useSectionInView";
import { useSplit } from "./useSplit";
import { useBranchSwitcher } from "./switcherPlace";
import { useStops } from "./useStops";

const CHANGES_KEYS = ["commit", "push", "branches", "leaveOut", "undo", "change", "file", "comment", "viewed", "lens", "foldAll", "grouping", "split", "wrap", "list", "full", "back"] as const;
const MIN_TICKS = 2;
const MAX_TICKS = 60;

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
    () => groups.flatMap(({ folder, files, crowded }) => (crowded && !open.folders.has(folder) ? [] : files)),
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
  const { t: msg } = useTranslation("ui");
  if (files.length < MIN_TICKS || files.length > MAX_TICKS) return null;
  return (
    <TickRail aria-label={msg("workspace.changedFiles")} className="inset-y-12 right-0 z-3 flex">
      {files.map((file) => (
        <Tick
          key={file.path}
          size="sm"
          current={file.path === current}
          done={isViewed(file)}
          aria-label={msg("workspace.goTo", { value0: file.path })}
          onClick={() => onPick(file.path)}
          hint={<><span className="wrap-anywhere">{file.path}</span><LineCounts added={file.additions} removed={file.deletions} /></>}
        />
      ))}
    </TickRail>
  );
}

/** Tells that the agent wrote to a file somewhere else on the page, like new messages in the chat. */
function LatestChange({ path, onShow }: { path: string | null; onShow: (path: string) => void }) {
  const { t: msg } = useTranslation("ui");
  if (path === null) return null;
  return (
    <div key={path} className="pointer-events-none absolute inset-x-0 bottom-full z-3 mb-3 flex animate-in justify-center fade-in slide-in-from-bottom-2 *:pointer-events-auto">
      <Button type="button" variant="secondary" size="pill" onClick={() => onShow(path)}>
        <PencilLineIcon aria-hidden="true" />
        {splitPath(path).name} {msg("workspace.justChanged")}
      </Button>
    </div>
  );
}

type ChangedFiles = ReturnType<typeof useChangedFiles>;

/** Which files are folded: the user decides, and starts over for a file that changed again. */
function useFolds({ isViewed, folded }: Pick<ChangedFiles, "isViewed"> & { folded: ReadonlySet<string> }) {
  const [folds, setFolds] = useState<Record<string, { version: string; open: boolean }>>({});
  const setOpen = useCallback((file: WorkspaceFileChange, open: boolean) => {
    setFolds((current) => ({ ...current, [file.path]: { version: file.version, open } }));
  }, []);
  const setAllOpen = (files: readonly WorkspaceFileChange[], open: boolean) => {
    setFolds((current) => ({ ...current, ...Object.fromEntries(files.map((file) => [file.path, { version: file.version, open }])) }));
  };
  const isOpen = (file: WorkspaceFileChange) => {
    const fold = folds[file.path];
    return fold?.version === file.version ? fold.open : !isViewed(file) && !folded.has(file.path) && opensByItself(file);
  };
  return { isOpen, setOpen, setAllOpen };
}

/** One function for good that runs the latest version, so files that stay the same are not drawn again. */
function useStable<Args extends unknown[]>(run: (...args: Args) => void): (...args: Args) => void {
  const latest = useRef(run);
  useEffect(() => {
    latest.current = run;
  });
  return useCallback((...args) => latest.current(...args), []);
}

/** Escape leaves the picked commit or the message before it closes the panel. */
function stepBackKey(leaveCommit: (() => void) | null, draft: CommitDraft, request: RequestWork): PanelKeyMap {
  if (leaveCommit) return { escape: () => leaveCommit() };
  if (request.form.open) return { escape: () => request.form.setOpen(false) };
  if (request.merging.asking) return { escape: () => request.merging.setAsking(false) };
  return draft.open ? { escape: () => draft.setOpen(false) } : {};
}

/** Shows the whole file, or only its changes again. */
function toggleLens(scroller: HTMLElement | null, index: number) {
  const section = scroller?.querySelectorAll<HTMLElement>("[data-file-section]")[index];
  section?.querySelector<HTMLElement>("[data-lens-toggle]")?.click();
}

/** What closes takes the focus with it, so the page gets it back. */
function useFocusAfter(open: boolean, ref: RefObject<HTMLElement | null>) {
  const wasOpen = useRef(open);
  useEffect(() => {
    if (wasOpen.current && !open) ref.current?.focus({ preventScroll: true });
    wasOpen.current = open;
  }, [open, ref]);
}

function linkedChange(reveal: WorkspaceFileReveal | null, workspaceKey: string | null): WorkspaceFileReveal | null {
  return reveal?.mode === "diff" && reveal.workspaceKey === workspaceKey ? reveal : null;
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

function ViewOptions({ step, anyOpen, onFoldAll, canSplit, split, toggleSplit, wrap, onToggleWrap }: ReturnType<typeof useSplit> & {
  step: (direction: 1 | -1) => void;
  /** Some file shows its lines. */
  anyOpen: boolean;
  onFoldAll: () => void;
  wrap: boolean;
  onToggleWrap: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  return (
    <StatusLineGroup aria-label={msg("workspace.viewOptions")}>
      <PanelAction icon={ArrowUpIcon} label={msg("workspace.previousChange")} shortcut="K" onClick={() => step(-1)} />
      <PanelAction icon={ArrowDownIcon} label={msg("workspace.nextChange")} shortcut="J" onClick={() => step(1)} />
      <PanelAction icon={anyOpen ? ChevronsDownUpIcon : ChevronsUpDownIcon} label={anyOpen ? msg("workspace.foldAllFiles") : msg("workspace.unfoldAllFiles")} shortcut="A" onClick={onFoldAll} />
      {canSplit ? (
        <PanelAction icon={split ? Rows2Icon : Columns2Icon} label={split ? msg("workspace.showInOneColumn") : msg("workspace.showSideBySide")} shortcut="S" onClick={toggleSplit} />
      ) : null}
      <PanelAction icon={WrapTextIcon} label={msg("workspace.wrapLongLines")} shortcut="W" aria-pressed={wrap} onClick={onToggleWrap} />
      <KeysHelp topics={CHANGES_KEYS} />
    </StatusLineGroup>
  );
}

function ReviewSummary({ files, isViewed, committed, navOpen, onToggleNav, byFolder, onToggleGrouping }: Pick<ChangedFiles, "files" | "isViewed"> & {
  committed: boolean;
  navOpen: boolean;
  onToggleNav: () => void;
  byFolder: boolean;
  onToggleGrouping: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  const viewed = files.filter(isViewed).length;
  return (
    <StatusLineGroup aria-label={msg("workspace.changedFiles")}>
      <PanelAction icon={ListIcon} label={navOpen ? msg("workspace.hideTheListOfFiles") : msg("workspace.showTheListOfFiles")} shortcut="E" aria-pressed={navOpen} onClick={onToggleNav} />
      {navOpen && files.length ? (
        <PanelAction icon={FolderTreeIcon} label={msg("workspace.listByFolder")} hint={byFolder ? msg("workspace.showAsAFlatList") : msg("workspace.listByFolder")} shortcut="G" aria-pressed={byFolder} onClick={onToggleGrouping} />
      ) : null}
      {files.length ? (
        <span className="flex items-center gap-2 px-2 tabular-nums">
          <span>{countLabel(files.length, "file")}</span>
          <LineCounts {...totals(files)} />
          {committed ? null : (
            <span className="ml-1 hidden items-center gap-1.5 @lg/panel:flex">
              <CellMeter percent={(viewed / files.length) * 100} tone={viewed === files.length ? "success" : "default"} />
              {viewed} {msg("workspace.viewedInline")}
            </span>
          )}
        </span>
      ) : null}
    </StatusLineGroup>
  );
}

/** Commits, with the files of the picked one. Before the first commit, only files. */
function ChangesNav({ history, changed, commit, onSelect, children }: {
  history: GitHistory | undefined;
  changed: number;
  commit: string | null;
  onSelect: (commitId: string | null) => void;
  children: ReactNode;
}) {
  return (
    <div className="size-full overflow-x-hidden overflow-y-auto">
      {history?.commits.length ? (
        <CommitList history={history} changed={changed} selected={commit} onSelect={onSelect}>{children}</CommitList>
      ) : children}
    </div>
  );
}

type ChangesProps = {
  workspace: ReturnType<typeof useSessionWorkspace>;
  reveal: WorkspaceFileReveal | null;
  sessionId: string | null;
  sessionTitle: string | null;
  /** Files may still change under the hands of the agent. */
  agentActive: boolean;
  onAskAgent: (text: string) => void;
  onOpenTerminal: () => void;
  /** The panel covers the chat, and with it the name of the branch. */
  covering: boolean;
};

/** Changed files and commits, or a way to start with them. */
export function ChangesView(props: ChangesProps) {
  const git = useGitWork(props.workspace);
  if (props.workspace.tree?.git_repository === false) return <StartHistory {...git} />;
  return <Changes {...props} git={git} />;
}

/** Every changed file in one scroll. */
function Changes({ workspace, reveal, sessionId, sessionTitle, agentActive, onAskAgent, onOpenTerminal, covering, git }: ChangesProps & {
  git: ReturnType<typeof useGitWork>;
}) {
  const { t: msg } = useTranslation("ui");
  const { workspaceQueryKey } = workspace;
  const { history } = git;
  const changes = useChangedFiles(workspace);
  const { version, markViewed } = changes;
  const source = useChangeSource(changes, history, workspaceQueryKey, reveal);
  const { commit, commitId, files, isViewed } = source;
  const { draft, actions, request } = useCommitting({ git, files: changes.files, workspaceKey: workspaceQueryKey, sessionId, sessionTitle, agentActive });
  const isOut = commit ? NO : draft.isOut;
  const openLink = useContext(OpenWorkspaceFileLinkContext);
  const scrollerRef = useRef<HTMLDivElement>(null);
  const splitting = useSplit(scrollerRef, files.length > 0);
  const wrap = usePanelPreferences((state) => state.wrap);
  const setPreferences = usePanelPreferences((state) => state.set);

  const target = commit ? null : linkedChange(reveal, workspaceQueryKey);
  const grouping = usePanelPreferences((state) => state.grouping);
  const arrangement = useMemo(() => arrangeChanges(files, grouping), [files, grouping]);
  const { groups } = arrangement;
  const { openFolders, toggleFolder, shown } = useOpenFolders(groups, target?.path ?? null);
  const { isOpen, setOpen, setAllOpen } = useFolds({ isViewed, folded: arrangement.folded });
  const { current, pass, scrollTo, scrollToOpening, stayAt } = useSectionInView(scrollerRef, shown.length);
  const { step, currentElement } = useStops(scrollerRef);
  const comment = useLineComments(scrollerRef);
  const nav = useNavigator({ start: "roomy", empty: false });
  const news = useLatestChange(changes.files);
  if (news.latest !== null && news.latest === current) news.dismiss();
  const index = Math.max(0, shown.findIndex((file) => file.path === current));

  useEffect(() => {
    claimFocus(scrollerRef.current);
  }, []);
  /** Someone who asks for a file wants to see its changes, also if it was folded. */
  const visit = (path: string) => {
    const file = shown.find((item) => item.path === path);
    if (!file || isOpen(file)) {
      scrollTo(path);
      return;
    }
    setOpen(file, true);
    scrollToOpening(path);
  };
  useLinkedFile(target, shown, (file) => {
    visit(file.path);
    claimFocus(scrollerRef.current);
  });
  useFocusAfter(draft.open || request.form.open, scrollerRef);
  useFocusAfter(commit !== null, scrollerRef);
  useFocusAfter(nav.covering && nav.open, scrollerRef);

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
  const leaveOut = useStable(draft.leaveOut);
  const discard = useStable((file: WorkspaceFileChange) => void actions.discard([file]));
  const stepFile = (direction: 1 | -1) => {
    // Before the first file was reached, the next one is the first.
    const next = shown[current === null ? 0 : index + direction];
    if (next) scrollTo(next.path);
  };
  const anyOpen = shown.some(isOpen);
  const foldAll = () => {
    if (current !== null) stayAt(current);
    setAllOpen(shown, !anyOpen);
  };
  const toggleGrouping = () => setPreferences({ grouping: grouping === "folders" ? "flat" : "folders" });
  const toggleWrap = () => setPreferences({ wrap: !wrap });
  const pick = (commitId: string | null) => {
    nav.picked();
    source.showCommit(commitId);
    if (scrollerRef.current) scrollerRef.current.scrollTop = 0;
  };
  const leaveCommit = useStable(() => pick(null));
  const openFile = commit ? undefined : shown[index];
  usePanelKeys({
    ...stepBackKey(commit ? leaveCommit : null, draft, request),
    ...(openFile ? {
      v: () => setViewed(openFile, !isViewed(openFile)),
      x: () => draft.leaveOut(openFile, !isOut(openFile)),
    } : {}),
    j: () => step(1),
    k: () => step(-1),
    c: () => comment(currentElement()),
    "shift+j": () => stepFile(1),
    "shift+k": () => stepFile(-1),
    a: foldAll,
    g: toggleGrouping,
    e: nav.toggle,
    s: splitting.toggleSplit,
    w: toggleWrap,
    z: () => void actions.undo(),
    d: () => toggleLens(scrollerRef.current, index),
  });

  return (
    <PanelSplit
      label={msg("workspace.changedFiles")}
      open={nav.open}
      covering={nav.covering}
      nav={(
        <ChangesNav history={history} changed={changes.files.length} commit={commitId} onSelect={pick}>
          <ChangeList
            arrangement={arrangement}
            current={current}
            isViewed={isViewed}
            isOut={isOut}
            openFolders={openFolders}
            onToggleFolder={toggleFolder}
            onPick={(path) => {
              nav.picked();
              visit(path);
            }}
            onOutChange={commit ? undefined : draft.leaveOut}
          />
        </ChangesNav>
      )}
    >
      <PanelWell>
        {commit ? <CommitHeader commit={commit} hasServer={history?.has_server ?? false} onBack={leaveCommit} /> : null}
        <div
          ref={scrollerRef}
          {...{ [SCROLLER_ATTRIBUTE]: "" }}
          data-wrap={wrap ? undefined : "off"}
          tabIndex={0}
          role="region"
          aria-label={msg("workspace.changes")}
          className="scrollbar-stable min-h-0 flex-1 overflow-auto outline-none"
        >
          <div className="flex min-h-full flex-col">
            {files.length === 0 ? <NoFiles commit={commit !== null} loading={source.loading} error={source.error} /> : (
              <ChangeSections
                groups={groups}
                openFolders={openFolders}
                onToggleFolder={toggleFolder}
                workspaceKey={workspaceQueryKey}
                version={version}
                commit={commitId}
                split={splitting.split}
                current={current}
                scrollerRef={scrollerRef}
                isOut={isOut}
                isOpen={isOpen}
                isViewed={isViewed}
                onOpenChange={setOpen}
                onViewedChange={setViewed}
                onShowFile={showFile}
                onOutChange={leaveOut}
                onDiscard={discard}
              />
            )}
          </div>
        </div>
        <FileTicks files={shown} current={current} isViewed={isViewed} onPick={visit} />
        {commit ? null : (
          <div className="relative shrink-0">
            <LatestChange
              path={news.latest}
              onShow={(path) => {
                news.dismiss();
                visit(path);
              }}
            />
            <CommitDock
              draft={draft}
              actions={actions}
              request={request}
              history={history}
              total={changes.files.length}
              paused={agentActive}
              onShowCommits={() => {
                if (!nav.open) nav.toggle();
              }}
              onAskAgent={onAskAgent}
              onOpenTerminal={onOpenTerminal}
              onMoveCommits={() => useBranchSwitcher.getState().open(covering ? "panel" : "chat", true)}
              branch={covering ? <BranchSwitcher workspace={workspace} place="panel" /> : null}
            />
          </div>
        )}
      </PanelWell>
      <PanelStatus>
        <ReviewSummary files={files} isViewed={isViewed} committed={commit !== null} navOpen={nav.open} onToggleNav={nav.toggle} byFolder={grouping === "folders"} onToggleGrouping={toggleGrouping} />
        {files.length ? (
          <ViewOptions step={step} anyOpen={anyOpen} onFoldAll={foldAll} {...splitting} wrap={wrap} onToggleWrap={toggleWrap} />
        ) : null}
      </PanelStatus>
    </PanelSplit>
  );
}
