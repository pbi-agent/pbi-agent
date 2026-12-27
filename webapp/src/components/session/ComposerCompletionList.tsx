import { useTranslation } from "react-i18next";
import { useEffect, useRef } from "react";
import { useComposerCompletions, type CompletionItem } from "../../hooks/useComposerCompletions";
import type { SlashCommandItem } from "../../types";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";

export const COMPLETIONS_PANEL_CLASS =
  "absolute inset-x-0 bottom-full z-30 mb-2 flex max-h-96 min-h-11 flex-col gap-px overflow-y-auto overscroll-contain rounded-lg border bg-popover p-1 text-popover-foreground shadow-lg";

function slashCommandKindLabel(kind: SlashCommandItem["kind"]): string {
  switch (kind) {
    case "local_command":
      return "built-in";
    case "command":
      return "project";
    case "extension":
      return "extension";
  }
}

export function ComposerCompletionList({ completions, applyCompletion }: {
  completions: ReturnType<typeof useComposerCompletions>;
  applyCompletion: (item: CompletionItem) => void;
}) {
  const { t: msg } = useTranslation("ui");
  const {
    completionMode,
    completionItems,
    completionOpen,
    completionLoading,
    completionError,
    completionStatusMessage,
    completionSelectedIndex,
  } = completions;
  const completionItemRefs = useRef<Array<HTMLButtonElement | null>>([]);
  useEffect(() => {
    if (!completionOpen) return;
    completionItemRefs.current[completionSelectedIndex]?.scrollIntoView?.({
      block: "nearest",
    });
  }, [completionItems, completionOpen, completionSelectedIndex]);

  const completionListStatus = completionError ?? completionStatusMessage;
  const showCompletionStatus =
    completionListStatus !== null && completionItems.length > 0;
  const showCompletionEmptyState =
    completionItems.length === 0 &&
    (completionLoading || completionError !== null || completionOpen);
  const completionEmptyText = completionError ?? (completionLoading
    ? completionStatusMessage ??
      (completionMode === "slash"
        ? msg("session.searchingCommands")
        : completionMode === "skill"
          ? msg("session.searchingSkills")
          : msg("session.searchingFilesAndAgents"))
    : completionStatusMessage ??
      (completionMode === "slash"
        ? msg("session.noMatchingCommands")
        : completionMode === "skill"
          ? msg("session.noMatchingSkills")
          : msg("session.noMatchingFilesOrAgents")));
  const completionLabel =
    completionMode === "slash"
      ? msg("session.slashCommandSuggestions")
      : completionMode === "skill"
        ? msg("session.skillSuggestions")
        : msg("session.workspaceFileAndAgentSuggestions");

  if (!completionOpen) return null;
  return (
    <div
      className={COMPLETIONS_PANEL_CLASS}
      role="listbox"
      aria-label={completionLabel}
    >
      {completionItems.length > 0 ? (
        completionItems.map((item, index) => (
          <Button
            key={item.key}
            ref={(element) => {
              completionItemRefs.current[index] = element;
            }}
            type="button"
            variant="option"
            onMouseMove={() => completions.setCompletionSelectedIndex(index)}
            role="option"
            aria-selected={index === completionSelectedIndex}
            data-active={index === completionSelectedIndex ? "" : undefined}
            className="h-auto min-h-8 w-full shrink-0 justify-between text-left"
            onMouseDown={(event) => {
              event.preventDefault();
              void applyCompletion(item);
            }}
          >
            <span className="flex min-w-0 items-center">
              <span className="min-w-0 truncate font-mono text-xs">
                {item.kind === "slash"
                  ? item.command.name
                  : item.kind === "skill"
                    ? `$${item.skill.name}`
                    : item.kind === "agent"
                      ? `@${item.agent.name} (agent)`
                    : `@${item.mention.path}`}
                {item.kind === "slash" && item.command.description ? (
                  <span className="font-sans font-normal text-muted-foreground">
                    {` (${item.command.description})`}
                  </span>
                ) : null}
                {item.kind === "skill" && item.skill.description ? (
                  <span className="font-sans font-normal text-muted-foreground">
                    {` (${item.skill.description})`}
                  </span>
                ) : null}
              </span>
            </span>
            {item.kind === "mention" ? (
              <Badge
                variant={item.mention.kind === "image" ? "secondary" : "outline"}
                data-kind={item.mention.kind}
              >
                {item.mention.kind}
              </Badge>
            ) : item.kind === "agent" ? (
              <Badge variant="outline" data-kind="agent">
                {item.agent.enabled === false ? msg("session.disabledAgent") : "agent"}
              </Badge>
            ) : item.kind === "skill" ? (
              <Badge variant="outline" data-kind="skill">
                {item.skill.enabled === false ? msg("session.disabledSkill") : msg("session.skillType")}
              </Badge>
            ) : item.kind === "slash" ? (
              <Badge
                variant={
                  item.command.kind === "local_command"
                    ? "secondary"
                    : item.command.kind === "command"
                      ? "outline"
                      : "warning"
                }
                data-kind={
                  item.command.kind === "local_command"
                    ? "built-in"
                    : item.command.kind === "command"
                      ? "project"
                      : "extension"
                }
              >
                {slashCommandKindLabel(item.command.kind)}
              </Badge>
            ) : null}
          </Button>
        ))
      ) : showCompletionEmptyState ? (
        <div className="shrink-0 p-3 text-xs text-muted-foreground">{completionEmptyText}</div>
      ) : null}
      {showCompletionStatus ? (
        <div className="shrink-0 px-3 pb-2 text-xs text-muted-foreground">
            {completionListStatus}
        </div>
      ) : null}
    </div>
  );
}
