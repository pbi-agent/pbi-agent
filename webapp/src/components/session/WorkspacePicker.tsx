import { ChevronDownIcon, FolderIcon, FolderOpenIcon } from "lucide-react";
import { useState } from "react";
import { useWorkspaceName } from "../../hooks/useWorkspaceName";
import { useWorkspaceSwitch } from "../../hooks/useWorkspaceSwitch";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuRadioGroup, DropdownMenuSeparator, DropdownMenuTrigger,
} from "../ui/dropdown-menu";
import { StatusLineItem } from "../ui/status-line";
import { MenuChoice } from "./MenuChoice";

/** The name of a folder, also for paths from Windows. */
function folderName(path: string): string {
  return path.split(/[/\\]/).filter(Boolean).at(-1) ?? path;
}

/** Stays open until the switch is done, so that it can tell when that fails. */
function Workspaces({ onSwitched }: { onSwitched: () => void }) {
  const { workspaces, isLoading, switchTo, pickFolder, isSwitching, isPicking, error, pickerMessage } = useWorkspaceSwitch({
    enabled: true, onSwitched,
  });
  const busy = isSwitching || isPicking;
  const message = error ?? pickerMessage;
  return (
    <>
      <DropdownMenuLabel>{isLoading ? "Loading workspaces…" : "Workspaces"}</DropdownMenuLabel>
      <DropdownMenuRadioGroup value={workspaces.find((workspace) => workspace.is_current)?.directory_key ?? ""} className="max-h-72 overflow-y-auto">
        {workspaces.map((workspace) => (
          <MenuChoice
            key={workspace.directory_key}
            value={workspace.directory_key}
            icon={FolderIcon}
            title={workspace.is_sandbox ? `Sandbox: ${folderName(workspace.display_path)}` : folderName(workspace.display_path)}
            detail={workspace.display_path}
            className="break-all"
            disabled={busy}
            onSelect={(event) => {
              if (workspace.is_current) return;
              event.preventDefault();
              switchTo(workspace.directory_key);
            }}
          />
        ))}
      </DropdownMenuRadioGroup>
      <DropdownMenuSeparator />
      <DropdownMenuItem
        disabled={busy}
        onSelect={(event) => {
          event.preventDefault();
          pickFolder();
        }}
      >
        <FolderOpenIcon aria-hidden="true" />
        Choose folder…
      </DropdownMenuItem>
      {message ? <p role="alert" className={`px-3 py-2 text-xs ${error ? "text-destructive" : "text-muted-foreground"}`}>{message}</p> : null}
    </>
  );
}

/** Names the workspace, and goes to another one. */
export function WorkspacePicker({ onDone }: {
  /** Back to the message, since that comes next. */
  onDone: () => void;
}) {
  const [open, setOpen] = useState(false);
  const workspace = useWorkspaceName(1);
  if (!workspace) return null;
  return (
    <DropdownMenu open={open} onOpenChange={setOpen}>
      <DropdownMenuTrigger asChild>
        <StatusLineItem aria-label={`Workspace: ${workspace.name}`} title={workspace.path} className="shrink">
          <FolderIcon aria-hidden="true" />
          <span data-drop="9" data-crop="workspace" className="truncate text-foreground">{workspace.name}</span>
          <ChevronDownIcon aria-hidden="true" data-drop="4" className="opacity-60" />
        </StatusLineItem>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        side="top"
        align="start"
        collisionPadding={12}
        aria-label="Switch workspace"
        className="w-88 max-w-(--radix-dropdown-menu-content-available-width)"
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          onDone();
        }}
      >
        <Workspaces onSwitched={() => setOpen(false)} />
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
