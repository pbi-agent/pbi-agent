import { useTranslation } from "react-i18next";
import { useState } from "react";
import { useWorkspaceName } from "../hooks/useWorkspaceName";
import { MetaBadge } from "./MetaBadge";
import { WorkspaceSwitcherDialog } from "./WorkspaceSwitcherDialog";
import { Tooltip, TooltipContent, TooltipTrigger } from "./ui/tooltip";

type WorkspaceBadgeProps = {
  tooltipSide?: "top" | "right" | "bottom" | "left";
};

export function WorkspaceBadge({ tooltipSide = "right" }: WorkspaceBadgeProps) {
  const { t } = useTranslation();
  const [switcherOpen, setSwitcherOpen] = useState(false);
  const workspace = useWorkspaceName(2);
  if (!workspace) return null;

  return (
    <>
      <Tooltip>
        <TooltipTrigger asChild>
          <button
            type="button"
            className="min-w-0 rounded-full text-left focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
            onClick={() => setSwitcherOpen(true)}
            aria-label={t("workspace")}
          >
            <MetaBadge truncate>{workspace.name}</MetaBadge>
          </button>
        </TooltipTrigger>
        <TooltipContent side={tooltipSide}>{workspace.path}</TooltipContent>
      </Tooltip>
      <WorkspaceSwitcherDialog open={switcherOpen} onOpenChange={setSwitcherOpen} />
    </>
  );
}
