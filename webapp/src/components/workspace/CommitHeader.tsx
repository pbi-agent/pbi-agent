import { useTranslation } from "react-i18next";
import { ExternalLinkIcon } from "lucide-react";
import type { GitCommit } from "../../types";
import { Button } from "../ui/button";
import { Kbd } from "../ui/kbd";
import { commitDetail } from "./commitLabels";

/** Names the commit whose changes are shown, and leads back to the open ones. */
export function CommitHeader({ commit, hasServer, onBack }: { commit: GitCommit; hasServer: boolean; onBack: () => void }) {
  const { t: msg } = useTranslation("ui");
  return (
    <header data-slot="commit-header" className="flex shrink-0 items-center gap-3 border-b px-3 py-2 text-xs">
      <div className="min-w-0 flex-1">
        <h2 className="truncate text-sm font-medium" title={commit.title}>{commit.title || msg("workspace.noMessage")}</h2>
        <p className="truncate text-muted-foreground">{commit.author}, {commitDetail(commit, hasServer)}</p>
      </div>
      {commit.link ? (
        <Button asChild size="icon-sm" variant="ghost">
          <a href={commit.link} target="_blank" rel="noreferrer" aria-label={msg("workspace.viewCommitOnTheServer")} title={msg("workspace.viewOn", { value0: new URL(commit.link).hostname })}>
            <ExternalLinkIcon aria-hidden="true" />
          </a>
        </Button>
      ) : null}
      <Button type="button" size="sm" variant="secondary" onClick={onBack}>{msg("workspace.backToChanges")}<Kbd>Esc</Kbd></Button>
    </header>
  );
}
