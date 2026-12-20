import { useCallback, type KeyboardEvent } from "react";
import { searchSlashCommands } from "../../api";
import { type CompletionItem } from "../../hooks/useComposerCompletions";
import { useSkillNamesByPath } from "../../hooks/useSkillCatalog";
import {
  buildAgentReplacement,
  buildMentionReplacement,
  buildSkillReplacement,
  buildSlashReplacement,
} from "./composerReplacements";
import type { ComposerEditor } from "./useComposerEditor";

const SLASH_COMMAND_COMPLETION_LIMIT = 200;

export function useComposerCompletionKeys(
  editor: ComposerEditor,
  submitValue: (text: string) => Promise<void>,
) {
  const { textareaRef, input, cursorIndex, resetHistoryBrowsing, applyInputState } = editor;
  const { completions, activeSlashCommand } = editor.suggestions;
  const {
    completionMode, completionItems, completionOpen, completionSelectedIndex,
    setCompletionSelectedIndex, closeCompletions,
  } = completions;
  const skillNamesByPath = useSkillNamesByPath();

  const applyCompletion = useCallback(
    (
      item: CompletionItem,
      currentText?: string,
      currentCursor?: number,
    ): { nextInput: string; nextCursor: number } | null => {
      const textValue = currentText ?? textareaRef.current?.value ?? input;
      const cursorValue =
        currentCursor ?? textareaRef.current?.selectionStart ?? cursorIndex;
      const nextState =
        item.kind === "mention"
          ? buildMentionReplacement(item.mention, skillNamesByPath, textValue, cursorValue)
          : item.kind === "agent"
            ? buildAgentReplacement(item.agent, textValue, cursorValue)
          : item.kind === "skill"
            ? buildSkillReplacement(item.skill, textValue, cursorValue)
            : buildSlashReplacement(item.command, textValue, cursorValue);
      if (!nextState) {
        return null;
      }

      resetHistoryBrowsing();
      applyInputState(nextState.nextInput, nextState.nextCursor);
      return nextState;
    },
    [applyInputState, skillNamesByPath, cursorIndex, input, resetHistoryBrowsing, textareaRef],
  );

  const handleSlashEnter = useCallback(async () => {
    const currentText = textareaRef.current?.value ?? input;
    const currentCursor = textareaRef.current?.selectionStart ?? cursorIndex;
    const selectedCompletion =
      completionMode === "slash"
        ? (completionItems[completionSelectedIndex] ?? completionItems[0])
        : undefined;

    if (selectedCompletion?.kind === "slash") {
      const nextState = buildSlashReplacement(
        selectedCompletion.command,
        currentText,
        currentCursor,
      );
      if (nextState) {
        await submitValue(nextState.nextInput);
        return;
      }
    }

    if (activeSlashCommand) {
      try {
        const commands = await searchSlashCommands(
          activeSlashCommand.query,
          SLASH_COMMAND_COMPLETION_LIMIT,
        );
        const firstMatch = commands[0];
        if (firstMatch) {
          const nextState = buildSlashReplacement(
            firstMatch,
            currentText,
            currentCursor,
          );
          if (nextState) {
            await submitValue(nextState.nextInput);
            return;
          }
        }
      } catch {
        // Fall back to submitting the current slash input unchanged.
      }
    }

    await submitValue(currentText);
  }, [
    activeSlashCommand,
    completionItems,
    completionMode,
    completionSelectedIndex,
    cursorIndex,
    input,
    submitValue,
    textareaRef,
  ]);

  const handleCompletionKey = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (!completionOpen) return false;
    const count = completionItems.length;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (count > 0) {
        const step = event.key === "ArrowDown" ? 1 : -1;
        setCompletionSelectedIndex((prev) => (prev + step + count) % count);
      }
      return true;
    }
    if (event.key === "Enter" && !event.shiftKey && completionMode === "slash") {
      event.preventDefault();
      void handleSlashEnter();
      return true;
    }
    if (count > 0 && (event.key === "Tab" || event.key === "Enter")) {
      event.preventDefault();
      applyCompletion(completionItems[completionSelectedIndex] ?? completionItems[0]);
      return true;
    }
    if (event.key === "Escape") {
      event.preventDefault();
      closeCompletions();
      return true;
    }
    return false;
  };

  return { applyCompletion, handleCompletionKey };
}
