import { useMemo } from "react";
import { useComposerCompletions } from "../../hooks/useComposerCompletions";
import { useFileExistence } from "../../hooks/useFileExistence";
import { useSkillCatalog } from "../../hooks/useSkillCatalog";
import {
  parseActiveMention,
  parseActiveSkillTag,
  parseActiveSlashCommand,
} from "./composerReplacements";
import { collectComposerFileTokens, parsePromptHighlights } from "./promptHighlights";

export function useComposerSuggestions({
  input, cursorIndex, enabled, workspaceKey, workspaceFileIndexGeneration, workspaceFileIndexRevision,
}: {
  input: string;
  cursorIndex: number;
  enabled: boolean;
  workspaceKey: string | null;
  workspaceFileIndexGeneration: string | null;
  workspaceFileIndexRevision: number | null;
}) {
  const shellInput = input.trimStart();
  const isShellMode = useMemo(() => input.trimStart().startsWith("!"), [input]);
  const skillNames = useSkillCatalog();
  const fileTokens = useMemo(
    () => collectComposerFileTokens(input, isShellMode),
    [input, isShellMode],
  );
  const activeSlashCommand = parseActiveSlashCommand(input, cursorIndex);
  const activeMention = activeSlashCommand
    ? null
    : parseActiveMention(input, cursorIndex);
  const activeSkillTag = activeSlashCommand || activeMention || isShellMode
    ? null
    : parseActiveSkillTag(input, cursorIndex);
  const activeCompletionMode = activeSlashCommand
    ? "slash"
    : activeMention
      ? "mention"
      : activeSkillTag
        ? "skill"
        : null;
  const activeCompletionQuery = activeSlashCommand?.query ?? activeMention?.query ?? activeSkillTag?.query ?? null;
  const activeMentionTokenKey = activeMention
    ? `${workspaceKey ?? ""}:${activeMention.start}`
    : null;
  const completions = useComposerCompletions({
    enabled,
    mode: activeCompletionMode,
    query: activeCompletionQuery,
    mentionTokenKey: activeMentionTokenKey,
    workspaceKey,
    fileIndexGeneration: workspaceFileIndexGeneration,
  });
  const {
    fileIndexGeneration: observedFileIndexGeneration,
    fileIndexRevision: observedFileIndexRevision,
  } = completions;
  const effectiveFileIndexGeneration =
    observedFileIndexGeneration ?? workspaceFileIndexGeneration;
  const effectiveFileIndexRevision =
    observedFileIndexGeneration === null
      ? workspaceFileIndexRevision
      : observedFileIndexGeneration === workspaceFileIndexGeneration
        && workspaceFileIndexRevision !== null
        && observedFileIndexRevision !== null
        ? Math.max(observedFileIndexRevision, workspaceFileIndexRevision)
        : observedFileIndexRevision;
  const { isFileKnown } = useFileExistence(fileTokens, {
    workspaceKey,
    indexGeneration: effectiveFileIndexGeneration,
    indexRevision: effectiveFileIndexRevision,
  });
  const shellCommandPreview = shellInput.slice(1).trim();
  const highlightSegments = parsePromptHighlights(input, {
    skillNames,
    isFileKnown,
    isShellMode,
  });

  return { completions, isShellMode, activeSlashCommand, shellCommandPreview, highlightSegments };
}
