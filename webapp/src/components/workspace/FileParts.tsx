import { useTranslation } from "react-i18next";
import { cn } from "@/lib/utils";
import { getWorkspaceFileIcon, getWorkspaceFolderIcon } from "../../lib/workspaceFileIcons";
import type { GitFileStatus } from "../../types";
import { STATUS_INFO } from "./fileTree";

function TreeIcon({ icon }: { icon: ReturnType<typeof getWorkspaceFileIcon> }) {
  return (
    <img
      className="size-4 shrink-0"
      src={icon.url}
      alt=""
      aria-hidden="true"
      draggable={false}
      data-icon-name={icon.iconName}
    />
  );
}

export function FileIcon({ path, image = false }: { path: string; image?: boolean }) {
  return <TreeIcon icon={getWorkspaceFileIcon(path, image ? "image" : undefined)} />;
}

export function FolderIcon({ path, open }: { path: string; open: boolean }) {
  return <TreeIcon icon={getWorkspaceFolderIcon(path, open)} />;
}

export function GitStatus({ status, className }: { status: GitFileStatus; className?: string }) {
  useTranslation("ui");
  const { label, className: tone } = STATUS_INFO[status];
  return (
    <span
      role="img"
      aria-label={label}
      title={label}
      data-git-status={status}
      className={cn("shrink-0 font-mono text-xs font-semibold", tone, className)}
    >
      {status}
    </span>
  );
}

/** A path that gives up its start first, so the end stays readable. */
export function FolderPath({ path, className }: { path: string; className?: string }) {
  return (
    <span dir="rtl" className={cn("min-w-0 truncate text-left", className)}>
      <bdi dir="ltr">{path}</bdi>
    </span>
  );
}

export function LineCounts({ added, removed, className }: {
  added: number | null | undefined;
  removed: number | null | undefined;
  className?: string;
}) {
  const { t: msg } = useTranslation("ui");
  if (!added && !removed) return null;
  return (
    <span className={cn("inline-flex shrink-0 gap-1.5 text-xs tabular-nums", className)}>
      {added ? <span className="text-(--diff-added)"><span className="sr-only">{msg("common.added")} </span>+{added}</span> : null}
      {removed ? <span className="text-(--diff-removed)"><span className="sr-only">{msg("common.removed")} </span>−{removed}</span> : null}
    </span>
  );
}
