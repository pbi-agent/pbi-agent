import type { GitCommit } from "../../types";
import { Button } from "../ui/button";
import { Kbd } from "../ui/kbd";
import { commitDetail } from "./commitLabels";

/** Names the commit whose changes are shown, and leads back to the open ones. */
export function CommitHeader({ commit, hasServer, onBack }: { commit: GitCommit; hasServer: boolean; onBack: () => void }) {
  return (
    <header data-slot="commit-header" className="flex shrink-0 items-center gap-3 border-b px-3 py-2 text-xs">
      <div className="min-w-0 flex-1">
        <h2 className="truncate text-sm font-medium" title={commit.title}>{commit.title || "No message"}</h2>
        <p className="truncate text-muted-foreground">{commit.author}, {commitDetail(commit, hasServer)}</p>
      </div>
      <Button type="button" size="sm" variant="secondary" onClick={onBack}>Back to changes<Kbd>Esc</Kbd></Button>
    </header>
  );
}
