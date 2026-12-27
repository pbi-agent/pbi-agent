import { msg } from "@/i18n";
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { fetchCommitDiff, fetchWorkspaceFileDiff, fetchWorkspaceFilePreview } from "../../api";
import type { GitFileStatus, WorkspaceFileDiffPayload, WorkspaceFilePreviewPayload } from "../../types";
import { workspaceMediaKind } from "../session/WorkspaceMediaPreview";
import { workspaceFileDiffQueryKey, workspaceFilePreviewQueryKey } from "../session/workspaceFileTreeQueries";
import { markFresh, parseFileDiff, plainFile, type FileDiff } from "./diffModel";

/** Files without changes can still be written to, for example when git ignores them. */
const CONTENT_REFRESH_MS = 3_000;

const PREVIEW_ERRORS: Record<NonNullable<WorkspaceFilePreviewPayload["error"]>, string> = {
  get not_found() { return msg("workspace.thisFileDoesNotExist"); },
  get binary() { return msg("workspace.binaryFilesCannotBeShown"); },
  get too_large() { return msg("workspace.thisFileIsTooLargeToShow"); },
  get outside_workspace() { return msg("workspace.thisFileIsOutsideTheWorkspace"); },
  get read_failed() { return msg("common.thisFileCouldNotBeRead"); },
};

const DIFF_ERRORS: Record<NonNullable<WorkspaceFileDiffPayload["error"]>, string> = {
  get not_git_repository() { return msg("workspace.thisWorkspaceIsNotAGitRepository"); },
  get not_found() { return msg("workspace.thisFileHasNoChanges"); },
  get binary() { return msg("workspace.changesInBinaryFilesCannotBeShown"); },
  get too_large() { return msg("workspace.theseChangesAreTooLargeToShow"); },
  get outside_workspace() { return msg("workspace.thisFileIsOutsideTheWorkspace"); },
  get git_failed() { return msg("workspace.gitCouldNotCompareThisFile"); },
};

export function isMarkdownPath(path: string): boolean {
  return /\.(?:md|markdown)$/i.test(path);
}

export function isSvgPath(path: string): boolean {
  return /\.svg$/i.test(path);
}

/** Media that has no text to compare or to show as source. */
export function isTextPath(path: string): boolean {
  return workspaceMediaKind(path) === null || isSvgPath(path);
}

export type WorkspaceFile = {
  pending: boolean;
  error: string | null;
  /** The file with its changes, or as one unchanged block. Null while loading or after an error. */
  diff: FileDiff | null;
  changed: boolean;
  /** Every line of the file is known, not only the ones around its changes. */
  complete: boolean;
  /** The file as it is now. */
  text: string | null;
};

/** Reading a new version keeps the old one on screen, unless another file was opened. */
function sameFile<Data>(path: string) {
  return (previous: Data | undefined, query: { queryKey: readonly unknown[] } | undefined) => (
    query?.queryKey[2] === path ? previous : undefined
  );
}

/** Parses each version once, and tells what is new when one follows another. */
function useParsedDiff(path: string, source: string | null): FileDiff | null {
  const [state, setState] = useState<{ path: string; source: string | null; diff: FileDiff | null }>({
    path, source: null, diff: null,
  });
  if (state.path === path && state.source === source) return state.diff;
  const diff = source === null ? null : parseFileDiff(source);
  if (diff && state.diff && state.path === path) markFresh(diff, state.diff);
  setState({ path, source, diff });
  return diff;
}

type FileRequest = { workspaceKey: string | null; path: string; enabled: boolean };

function useChanges({ workspaceKey, path, enabled, version, commit }: FileRequest & { version: string | null; commit: string | null }) {
  const { data, error, isPending, isSuccess } = useQuery({
    queryKey: commit === null ? workspaceFileDiffQueryKey(workspaceKey, path, version) : ["git-commit-diff", workspaceKey, path, commit],
    queryFn: () => (commit === null ? fetchWorkspaceFileDiff(workspaceKey, path) : fetchCommitDiff(workspaceKey, commit, path)),
    enabled,
    placeholderData: sameFile<WorkspaceFileDiffPayload>(path),
  });
  const diff = useParsedDiff(path, enabled ? data?.diff ?? null : null);
  return {
    pending: isPending,
    // A file that was only renamed has a status but no changed lines.
    unchanged: isSuccess && !diff?.blocks.length,
    diff: diff?.blocks.length ? diff : null,
    complete: data?.complete === true,
    error: error?.message ?? (data?.error ? DIFF_ERRORS[data.error] : null),
  };
}

function useContent({ workspaceKey, path, enabled }: FileRequest) {
  const { data, error, isPending } = useQuery({
    queryKey: workspaceFilePreviewQueryKey(workspaceKey, path),
    queryFn: () => fetchWorkspaceFilePreview(workspaceKey, path),
    enabled,
    refetchInterval: CONTENT_REFRESH_MS,
    placeholderData: sameFile<WorkspaceFilePreviewPayload>(path),
  });
  const text = data?.content ?? null;
  const diff = useMemo(() => (text === null ? null : plainFile(text)), [text]);
  return {
    pending: isPending,
    text,
    diff,
    error: error?.message ?? (data?.error ? PREVIEW_ERRORS[data.error] : null),
  };
}

/** Reads one file together with its git changes, and keeps it up to date. */
export function useWorkspaceFile({ workspaceKey, path, status, version, commit = null, enabled = true, changesOnly = false }: {
  workspaceKey: string | null;
  path: string;
  status: GitFileStatus | null;
  /** Changes whenever a file in the workspace does. */
  version: string | null;
  /** Reads what this commit changed, instead of what changed since the last one. */
  commit?: string | null;
  enabled?: boolean;
  /** Leave out the text of files without changed lines. */
  changesOnly?: boolean;
}): WorkspaceFile {
  const readable = enabled && isTextPath(path);
  const changes = useChanges({ workspaceKey, path, version, commit, enabled: readable && status !== null });
  const plain = !changesOnly && status !== "D" && (status === null || changes.unchanged);
  const content = useContent({ workspaceKey, path, enabled: readable && plain });

  if (status !== null && changes.diff) {
    const { diff, complete } = changes;
    const text = complete && status !== "D" ? diff.newLines.join("\n") : null;
    return { pending: false, error: null, diff, changed: true, complete, text };
  }
  const { pending } = plain ? content : changes;
  return {
    pending: isTextPath(path) && pending,
    error: content.diff ? null : content.error ?? changes.error,
    diff: plain ? content.diff : null,
    changed: false,
    complete: true,
    text: content.text,
  };
}
