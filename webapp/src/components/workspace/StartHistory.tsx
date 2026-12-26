import { GitBranchIcon } from "lucide-react";
import { useState } from "react";
import { startGitRepository } from "../../api";
import { Button } from "../ui/button";
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "../ui/empty";
import { PanelStatus, PanelWell } from "./PanelParts";
import type { useGitWork } from "./useGitWork";

/** For folders without a git repository. */
export function StartHistory({ folder, run, running }: ReturnType<typeof useGitWork>) {
  const [error, setError] = useState<string | null>(null);
  async function start() {
    const result = await run(() => startGitRepository(folder));
    setError(result.error?.message ?? null);
  }
  return (
    <>
      <PanelWell>
        <Empty>
          <EmptyHeader>
            <EmptyMedia variant="icon"><GitBranchIcon /></EmptyMedia>
            <EmptyTitle>This folder has no history yet</EmptyTitle>
            <EmptyDescription>
              Start one to see what changes, and to go back when something breaks. It creates a git repository on this
              computer, with a .gitignore file if there is none.
            </EmptyDescription>
          </EmptyHeader>
          <EmptyContent>
            <Button type="button" disabled={running} onClick={() => void start()}>Start a history</Button>
            {error ? <p role="alert" className="text-xs text-destructive">{error}</p> : null}
          </EmptyContent>
        </Empty>
      </PanelWell>
      <PanelStatus />
    </>
  );
}
