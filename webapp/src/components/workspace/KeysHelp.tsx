import { KeyboardIcon } from "lucide-react";
import { useState } from "react";
import { Kbd } from "../ui/kbd";
import { Popover, PopoverContent, PopoverTrigger } from "../ui/popover";
import { StatusLineItem } from "../ui/status-line";
import { COMMIT_KEY, PUSH_KEY } from "./commitKeys";
import { BRANCHES_KEY } from "./switcherPlace";
import { usePanelKeys } from "./panelKeys";

const KEYS = {
  change: [["J", "K"], "Next or previous change"],
  file: [["\u21e7J", "\u21e7K"], "Next or previous file"],
  lens: [["D"], "Only the changes, or the whole file"],
  preview: [["P"], "Rendered page"],
  comment: [["C"], "Comment on the change"],
  viewed: [["V"], "Mark the file as viewed"],
  commit: [[COMMIT_KEY.hint], "Do the next step"],
  push: [[PUSH_KEY.hint], "Commit and push"],
  branches: [[BRANCHES_KEY.hint], "Branches"],
  leaveOut: [["X"], "Leave the file out of the commit"],
  undo: [["Z"], "Undo the last git action"],
  foldAll: [["A"], "Fold or unfold all files"],
  grouping: [["G"], "List by folder, or flat"],
  split: [["S"], "Side by side"],
  wrap: [["W"], "Wrap long lines"],
  list: [["E"], "Show or hide the list"],
  search: [["/"], "Go to a file"],
  full: [["F"], "Full mode"],
  back: [["Esc"], "One step back"],
} as const satisfies Record<string, readonly [readonly string[], string]>;

export type KeyTopic = keyof typeof KEYS;

/** All keys of a view in one place. The question mark opens it. */
export function KeysHelp({ topics }: { topics: readonly KeyTopic[] }) {
  const [open, setOpen] = useState(false);
  usePanelKeys({ "?": () => setOpen(true) });
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <StatusLineItem aria-label="Keyboard shortcuts" aria-keyshortcuts="?" title="Keyboard shortcuts (?)">
          <KeyboardIcon aria-hidden="true" />
        </StatusLineItem>
      </PopoverTrigger>
      <PopoverContent side="top" align="end" collisionPadding={12} aria-label="Keyboard shortcuts" className="w-64">
        <dl className="flex flex-col gap-1.5 text-xs">
          {topics.map((topic) => {
            const [keys, text] = KEYS[topic];
            return (
              <div key={topic} className="flex items-center justify-between gap-4">
                <dt className="text-muted-foreground">{text}</dt>
                <dd className="flex gap-1">{keys.map((key) => <Kbd key={key}>{key}</Kbd>)}</dd>
              </div>
            );
          })}
        </dl>
        <p className="text-xs text-muted-foreground">Click a line number, or drag over several, to comment on code.</p>
      </PopoverContent>
    </Popover>
  );
}
