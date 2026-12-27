import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import { KeyboardIcon } from "lucide-react";
import { useState } from "react";
import { Kbd } from "../ui/kbd";
import { Popover, PopoverContent, PopoverTrigger } from "../ui/popover";
import { StatusLineItem } from "../ui/status-line";
import { COMMIT_KEY, PUSH_KEY } from "./commitKeys";
import { BRANCHES_KEY } from "./switcherPlace";
import { usePanelKeys } from "./panelKeys";

const KEYS = () => ({
  change: [["J", "K"], msg("workspace.nextOrPreviousChange")],
  file: [["\u21e7J", "\u21e7K"], msg("workspace.nextOrPreviousFile")],
  lens: [["D"], msg("workspace.onlyTheChangesOrTheWholeFile")],
  preview: [["P"], msg("workspace.renderedPage")],
  comment: [["C"], msg("workspace.commentOnTheChange")],
  viewed: [["V"], msg("workspace.markTheFileAsViewed")],
  commit: [[COMMIT_KEY.hint], msg("workspace.doTheNextStep")],
  push: [[PUSH_KEY.hint], msg("workspace.commitAndPush")],
  branches: [[BRANCHES_KEY.hint], msg("common.branches")],
  leaveOut: [["X"], msg("workspace.leaveTheFileOutOfTheCommit")],
  undo: [["Z"], msg("workspace.undoTheLastGitAction")],
  foldAll: [["A"], msg("workspace.foldOrUnfoldAllFiles")],
  grouping: [["G"], msg("workspace.listByFolderOrFlat")],
  split: [["S"], msg("workspace.sideBySide")],
  wrap: [["W"], msg("workspace.wrapLongLines")],
  list: [["E"], msg("workspace.showOrHideTheList")],
  search: [["/"], msg("workspace.goToAFile")],
  full: [["F"], msg("workspace.fullMode")],
  back: [["Esc"], msg("workspace.oneStepBack")],
} as const satisfies Record<string, readonly [readonly string[], string]>);

export type KeyTopic = keyof ReturnType<typeof KEYS>;

/** All keys of a view in one place. The question mark opens it. */
export function KeysHelp({ topics }: { topics: readonly KeyTopic[] }) {
  const { t: msg } = useTranslation("ui");
  const [open, setOpen] = useState(false);
  usePanelKeys({ "?": () => setOpen(true) });
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <StatusLineItem aria-label={msg("workspace.keyboardShortcuts")} aria-keyshortcuts="?" title={msg("workspace.shortcutsHint")}>
          <KeyboardIcon aria-hidden="true" />
        </StatusLineItem>
      </PopoverTrigger>
      <PopoverContent side="top" align="end" collisionPadding={12} aria-label={msg("workspace.keyboardShortcuts")} className="w-64">
        <dl className="flex flex-col gap-1.5 text-xs">
          {topics.map((topic) => {
            const [keys, text] = KEYS()[topic];
            return (
              <div key={topic} className="flex items-center justify-between gap-4">
                <dt className="text-muted-foreground">{text}</dt>
                <dd className="flex gap-1">{keys.map((key) => <Kbd key={key}>{key}</Kbd>)}</dd>
              </div>
            );
          })}
        </dl>
        <p className="text-xs text-muted-foreground">{msg("workspace.clickALineNumberOrDragOver")}</p>
      </PopoverContent>
    </Popover>
  );
}
