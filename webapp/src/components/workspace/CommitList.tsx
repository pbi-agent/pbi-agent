import { useTranslation } from "react-i18next";
import { countLabel } from "@/i18n/format";
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import type { GitHistory } from "../../types";
import { commitDetail } from "./commitLabels";

const ROW = "relative flex w-full min-w-0 cursor-pointer flex-col rounded-md py-1 pr-2 pl-7 text-left text-xs outline-none hover:bg-hover focus-visible:ring-2 focus-visible:ring-ring/60 data-selected:bg-primary/12";

function Stop({ look, selected, onClick, title, detail, children }: {
  /** `open` is not committed, `local` is only on this computer. */
  look: "open" | "local" | "done";
  selected: boolean;
  onClick: () => void;
  title: string;
  detail: string;
  /** Files of this stop, shown while it is selected. */
  children: ReactNode;
}) {
  return (
    <li data-slot="history-stop" data-look={look}>
      <button type="button" className={ROW} data-selected={selected || undefined} aria-current={selected || undefined} title={title} onClick={onClick}>
        <span className={cn("w-full truncate font-medium", selected && "text-primary")}>{title}</span>
        <span className="w-full truncate text-muted-foreground">{detail}</span>
      </button>
      {selected ? <div data-slot="history-files">{children}</div> : null}
    </li>
  );
}

/** The way back from the open changes through the latest commits. */
export function CommitList({ history, changed, selected, onSelect, children }: {
  history: GitHistory;
  /** Files that are not committed. */
  changed: number;
  selected: string | null;
  onSelect: (commitId: string | null) => void;
  /** Files of the selected stop. */
  children: ReactNode;
}) {
  const { t: msg } = useTranslation("ui");
  return (
    <section aria-label="Commits" className="px-1 py-2">
      <ol data-slot="history-line">
        <Stop
          look="open"
          selected={selected === null}
          title={msg("workspace.notCommitted")}
          detail={changed ? countLabel(changed, "file") : msg("workspace.noChanges")}
          onClick={() => onSelect(null)}
        >
          {children}
        </Stop>
        {history.commits.map((commit) => (
          <Stop
            key={commit.id}
            look={history.has_server && commit.local ? "local" : "done"}
            selected={selected === commit.id}
            title={commit.title || msg("workspace.noMessage")}
            detail={commitDetail(commit, history.has_server)}
            onClick={() => onSelect(commit.id)}
          >
            {children}
          </Stop>
        ))}
      </ol>
    </section>
  );
}
