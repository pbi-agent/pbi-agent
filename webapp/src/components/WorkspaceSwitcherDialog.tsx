import { useTranslation } from "react-i18next";
import { AlertTriangleIcon, CheckIcon, FolderOpenIcon } from "lucide-react";
import { useWorkspaceSwitch } from "../hooks/useWorkspaceSwitch";
import { cn } from "../lib/utils";
import { Alert, AlertDescription } from "./ui/alert";
import { Button } from "./ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "./ui/dialog";
import { Separator } from "./ui/separator";

type WorkspaceSwitcherDialogProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
};

export function WorkspaceSwitcherDialog({
  open,
  onOpenChange,
}: WorkspaceSwitcherDialogProps) {
  const { t: msg } = useTranslation("ui");
  const { workspaces, isLoading, switchTo, pickFolder, isSwitching, isPicking, error, pickerMessage } = useWorkspaceSwitch({
    enabled: open,
    onSwitched: () => onOpenChange(false),
  });

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="flex max-h-dvh flex-col sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{msg("common.switchWorkspace")}</DialogTitle>
          <DialogDescription>
            {msg("other.chooseARecentFolderRunningWorkStays")}
          </DialogDescription>
        </DialogHeader>

        {error ? (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        ) : null}
        <div className="flex max-h-80 min-h-0 flex-col gap-1 overflow-y-auto">
          {isLoading ? (
            <div className="px-3 py-6 text-center text-sm text-muted-foreground">
              {msg("other.loadingRecentWorkspaces")}
            </div>
          ) : workspaces.length ? (
            workspaces.map((workspace) => (
              <button
                key={workspace.directory_key}
                type="button"
                aria-current={workspace.is_current ? "page" : undefined}
                data-current={workspace.is_current ? "true" : undefined}
                className={cn(
                  "flex w-full items-center gap-3 rounded-md px-3 py-2 text-left transition-colors outline-none hover:bg-hover focus-visible:ring-3 focus-visible:ring-ring/50 disabled:pointer-events-none disabled:opacity-50",
                  workspace.is_current && "bg-muted",
                )}
                disabled={isSwitching}
                onClick={() => {
                  if (!workspace.is_current) {
                    switchTo(workspace.directory_key);
                  }
                }}
              >
                <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                  <div className="truncate text-sm font-medium text-foreground">
                    {workspace.display_path}
                  </div>
                  <div className="truncate font-mono text-xs text-muted-foreground">
                    {workspace.is_sandbox ? `${msg("other.sandbox")} ` : ""}
                    {workspace.root_path}
                  </div>
                </div>
                {workspace.is_current ? (
                  <CheckIcon className="size-4 text-muted-foreground" />
                ) : null}
              </button>
            ))
          ) : (
            <div className="px-3 py-6 text-center text-sm text-muted-foreground">
              {msg("other.noRecentWorkspacesYet")}
            </div>
          )}
        </div>

        <Separator />

        <Button
          type="button"
          variant="outline"
          size="lg"
          className="w-full"
          onClick={pickFolder}
          disabled={isPicking}
        >
          <FolderOpenIcon data-icon="inline-start" />
          {msg("common.chooseFolder")}
        </Button>
        {pickerMessage ? (
          <Alert data-workspace-picker-warning="">
            <AlertTriangleIcon />
            <AlertDescription>{pickerMessage}</AlertDescription>
          </Alert>
        ) : null}
      </DialogContent>
    </Dialog>
  );
}