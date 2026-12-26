import { useQuery } from "@tanstack/react-query";
import { CheckIcon, ChevronDownIcon, GitBranchIcon } from "lucide-react";
import { useState } from "react";
import { timeAgo } from "@/lib/timeAgo";
import { fetchGitBranches } from "../../api";
import type { GitBranch } from "../../types";
import { Popover, PopoverContent, PopoverTrigger } from "../ui/popover";
import { StatusLineItem } from "../ui/status-line";
import { MiddleCrop } from "../workspace/MiddleCrop";
import { PickList, PickText } from "../workspace/PickList";
import { matchesBranch } from "../workspace/branchChoices";
import { BRANCHES_KEY, useBranchSwitcher } from "../workspace/switcherPlace";
import { BRANCHES } from "../workspace/useGitWork";
import type { NewSessionPlace } from "./useNewSessionPlace";
import type { useSessionWorkspace } from "./useSessionWorkspace";

type BasePickerProps = {
  place: NewSessionPlace;
  base: string | null;
  workspace: Pick<ReturnType<typeof useSessionWorkspace>, "workspaceQueryKey" | "tree">;
  /** Back to the message, since that comes next. */
  onDone: () => void;
};

function BaseList({ place, base, workspace, onPicked }: Omit<BasePickerProps, "onDone"> & { onPicked: () => void }) {
  const { workspaceQueryKey, tree } = workspace;
  const [query, setQuery] = useState("");
  const { data, error } = useQuery({
    queryKey: [BRANCHES, workspaceQueryKey],
    queryFn: () => fetchGitBranches(workspaceQueryKey),
  });
  const chosen = base ?? tree?.git_branch;
  const items = (data?.branches ?? [])
    .filter((branch) => matchesBranch(branch, query))
    .map((branch: GitBranch) => ({ key: branch.name, branch }));
  return (
    <>
      <PickList
        label="Find a branch to start from"
        listLabel="Branches"
        query={query}
        onQuery={setQuery}
        items={items}
        onPick={({ branch }) => {
          place.choose({ kind: "new", base: branch.current ? null : branch.name });
          onPicked();
        }}
      >
        {({ branch }) => (
          <>
            {branch.name === chosen ? <CheckIcon aria-hidden="true" /> : <GitBranchIcon aria-hidden="true" className="text-muted-foreground" />}
            <PickText title={branch.name} detail={`${branch.title}, ${timeAgo(branch.date)}`} />
            {branch.remote ? <span className="shrink-0 text-xs text-muted-foreground">{branch.remote}</span> : null}
          </>
        )}
      </PickList>
      {error ? <p role="alert" className="text-xs text-destructive">{error.message}</p> : null}
    </>
  );
}

/** The branch that a new worktree starts from. It stands where the branch of the project folder is otherwise. */
export function BasePicker({ onDone, ...props }: BasePickerProps) {
  const { base, workspace: { tree } } = props;
  const { place: openPlace, open, close } = useBranchSwitcher();
  const from = base ?? tree?.git_branch ?? tree?.git_detached_head?.slice(0, 7) ?? "here";
  return (
    <Popover open={openPlace === "chat"} onOpenChange={(next) => (next ? open("chat") : close())}>
      <PopoverTrigger asChild>
        <StatusLineItem
          aria-label={`Starts from ${from}`}
          aria-keyshortcuts={BRANCHES_KEY.keys}
          title={`The worktree starts from ${from} (${BRANCHES_KEY.hint})`}
          className="max-w-full shrink"
        >
          <GitBranchIcon aria-hidden="true" />
          <span data-drop="8">from</span>
          <MiddleCrop text={from} />
          <ChevronDownIcon aria-hidden="true" data-drop="4" className="opacity-60" />
        </StatusLineItem>
      </PopoverTrigger>
      <PopoverContent
        side="top"
        align="start"
        collisionPadding={12}
        aria-label="Start from"
        className="w-104 max-w-(--radix-popover-content-available-width)"
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          onDone();
        }}
      >
        <BaseList {...props} onPicked={close} />
      </PopoverContent>
    </Popover>
  );
}
