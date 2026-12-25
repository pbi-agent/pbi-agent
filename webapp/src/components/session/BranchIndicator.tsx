import { GitBranch, GitCommitHorizontal } from "lucide-react";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";

export function BranchIndicator({ branch, detachedHead }: {
  branch?: string | null;
  detachedHead?: string | null;
}) {
  if (!branch && !detachedHead) return null;
  const Icon = branch ? GitBranch : GitCommitHorizontal;
  const description = branch ? `Current branch: ${branch}` : `Detached HEAD at ${detachedHead}`;
  const label = branch || `Detached at ${detachedHead?.slice(0, 7)}`;
  const suffix = label.length > 20 ? label.slice(-8) : "";

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span
          tabIndex={0}
          role="group"
          aria-label={description}
          className="flex min-w-0 items-center gap-1 rounded-sm text-xs text-muted-foreground focus-visible:ring-2 focus-visible:ring-ring"
        >
          <Icon className="size-3.5 shrink-0" aria-hidden="true" />
          <span className="flex min-w-0 whitespace-nowrap">
            <span className="truncate">{suffix ? label.slice(0, -suffix.length) : label}</span>
            {suffix && <span className="max-w-1/2 shrink-0 truncate">{suffix}</span>}
          </span>
        </span>
      </TooltipTrigger>
      <TooltipContent className="max-w-64">
        <span className="wrap-anywhere">{description}</span>
      </TooltipContent>
    </Tooltip>
  );
}
