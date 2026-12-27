import { useTranslation } from "react-i18next";
import { countLabel } from "@/i18n/format";
import { PanelLeftIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import type { GitFileStatus } from "../../types";
import type { WorkspaceFileReveal } from "../session/workspaceFileLinks";
import { StatusLineGroup } from "../ui/status-line";
import { FileDocument, type OpenDocument } from "./FileDocument";
import { FileExplorer } from "./FileExplorer";
import { Launchpad } from "./Launchpad";
import { PanelAction, PanelStatus, PanelWell } from "./PanelParts";
import { PanelSplit } from "./PanelSplit";
import { claimFocus } from "./claimFocus";
import type { DocumentLens } from "./documentLens";
import { usePanelKeys } from "./panelKeys";
import { usePanelPreferences } from "./panelPreferences";
import { useNavigator } from "./useNavigator";
import { isTextPath } from "./useWorkspaceFile";
import { useWorkspaceTree } from "./useWorkspaceTree";

const NO_FILES: string[] = [];

function revealedDocument(reveal: WorkspaceFileReveal, revision: number): OpenDocument {
  return { path: reveal.path, lines: reveal.lines, lens: reveal.mode === "diff" ? "diff" : null, revision };
}

/** The open file. A link from the chat replaces it, and so does a pick from the tree. */
function useOpenDocument(workspaceKey: string | null, reveal: WorkspaceFileReveal | null) {
  const asked = reveal?.workspaceKey === workspaceKey ? reveal : null;
  const [state, setState] = useState<{ document: OpenDocument | null; reveal: WorkspaceFileReveal | null }>({
    document: null, reveal: null,
  });
  if (asked && asked !== state.reveal) {
    setState({ document: revealedDocument(asked, (state.document?.revision ?? 0) + 1), reveal: asked });
  }
  function open(path: string, lens: DocumentLens | null) {
    setState((current) => ({
      ...current,
      document: { path, lens, lines: null, revision: (current.document?.revision ?? 0) + 1 },
    }));
  }
  return { document: state.document, open };
}

export function FilesView({ workspaceKey, reveal, onReview }: {
  workspaceKey: string | null;
  reveal: WorkspaceFileReveal | null;
  /** Shows all changed files. */
  onReview: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  const tree = useWorkspaceTree(workspaceKey);
  const { document, open } = useOpenDocument(workspaceKey, reveal);
  const searchRef = useRef<HTMLInputElement>(null);
  const pageRef = useRef<HTMLDivElement>(null);
  const remembered = usePanelPreferences((state) => state.explorerOpen);
  const recent = usePanelPreferences((state) => state.recent[workspaceKey ?? ""]) ?? NO_FILES;
  const remember = usePanelPreferences((state) => state.remember);
  // A link from the chat asks for one file, so that file gets all the room.
  const nav = useNavigator({ start: reveal === null && remembered, empty: document === null, remember: true });
  const path = document?.path ?? null;
  const revision = document?.revision ?? 0;

  useEffect(() => {
    if (path !== null) remember(workspaceKey ?? "", path);
  }, [path, remember, workspaceKey]);

  const fromSearch = useRef(false);
  useEffect(() => {
    // A search ends in the file it found, where the keys of the page work.
    if (fromSearch.current) pageRef.current?.focus({ preventScroll: true });
    // Links and shortcuts leave the focus in the chat, so the panel takes it once.
    else claimFocus(revision > 0 ? pageRef.current : searchRef.current);
    fromSearch.current = false;
  }, [revision]);

  function pick(next: string, status: GitFileStatus | null) {
    fromSearch.current = globalThis.document.activeElement === searchRef.current;
    open(next, status !== null && isTextPath(next) ? "diff" : null);
    nav.picked();
  }

  usePanelKeys({
    e: nav.toggle,
    "/": () => {
      // The next letter already belongs to the search, so the field has to be ready right away.
      if (!nav.open) flushSync(nav.toggle);
      const field = searchRef.current;
      field?.focus();
      // A list that covers the page can take the focus once it is on its way in.
      if (globalThis.document.activeElement !== field) requestAnimationFrame(() => field?.focus());
    },
  });

  return (
    <PanelSplit
      label={msg("workspace.fileTree")}
      open={nav.open}
      covering={nav.covering}
      nav={(
        <FileExplorer
          items={tree.items}
          loading={tree.loading}
          error={tree.error}
          selected={path}
          revision={revision}
          onOpen={pick}
          searchRef={searchRef}
        />
      )}
    >
      {document ? (
        <FileDocument
          document={document}
          workspaceKey={workspaceKey}
          status={tree.statuses.get(document.path) ?? null}
          version={tree.version}
          navOpen={nav.open}
          onToggleNav={nav.toggle}
          scrollerRef={pageRef}
        />
      ) : (
        <>
          <PanelWell>
            <Launchpad items={tree.items} recent={recent} statuses={tree.statuses} onOpen={pick} onReview={onReview} />
          </PanelWell>
          <PanelStatus>
            <StatusLineGroup aria-label={msg("workspace.files")}>
              <PanelAction icon={PanelLeftIcon} label={nav.open ? msg("workspace.hideFiles") : msg("workspace.showFiles")} shortcut="E" aria-pressed={nav.open} onClick={nav.toggle} />
              <span className="px-2 tabular-nums">
                {countLabel(tree.fileCount, "file") + (tree.truncated ? msg("workspace.listCutShort") : "")}
              </span>
            </StatusLineGroup>
          </PanelStatus>
        </>
      )}
    </PanelSplit>
  );
}
