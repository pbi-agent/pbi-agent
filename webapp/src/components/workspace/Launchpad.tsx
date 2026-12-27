import { useTranslation } from "react-i18next";
import type { GitFileStatus, WorkspaceFileTreeItem } from "../../types";
import { Kbd } from "../ui/kbd";
import { FileIcon, FolderPath, GitStatus } from "./FileParts";
import { splitPath } from "./fileTree";

const MAX_CHANGED = 6;

type OpenFile = (path: string, status: GitFileStatus | null) => void;

function FileList({ title, paths, statuses, onOpen, children }: {
  title: string;
  paths: string[];
  statuses: ReadonlyMap<string, GitFileStatus | null>;
  onOpen: OpenFile;
  children?: React.ReactNode;
}) {
  if (!paths.length) return null;
  return (
    <section className="flex flex-col gap-1">
      <h3 className="flex items-center justify-between px-2 text-xs font-medium text-muted-foreground">
        {title}
        {children}
      </h3>
      <ul>
        {paths.map((path) => {
          const { folder, name } = splitPath(path);
          const status = statuses.get(path) ?? null;
          return (
            <li key={path}>
              <button
                type="button"
                title={path}
                className="flex h-7 w-full min-w-0 cursor-pointer items-center gap-2 rounded-md px-2 text-left text-xs outline-none hover:bg-hover focus-visible:ring-2 focus-visible:ring-ring/60"
                onClick={() => onOpen(path, status)}
              >
                <FileIcon path={path} />
                <span className="shrink-0">{name}</span>
                <FolderPath path={folder} className="flex-1 text-muted-foreground" />
                {status ? <GitStatus status={status} /> : null}
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** What there is to do while no file is open. */
export function Launchpad({ items, recent, statuses, onOpen, onReview }: {
  items: WorkspaceFileTreeItem[];
  recent: string[];
  statuses: ReadonlyMap<string, GitFileStatus | null>;
  onOpen: OpenFile;
  onReview: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  const changed = items.filter((item) => item.git_status);
  const known = recent.filter((path) => statuses.has(path));
  return (
    <div className="flex min-h-0 flex-1 flex-col items-center overflow-y-auto p-6">
      <div className="my-auto flex w-full max-w-sm flex-col gap-5">
        <p className="px-2 text-sm text-muted-foreground">
          {msg("workspace.pickAFileOrPress")} <Kbd>/</Kbd> {msg("workspace.andTypePartOfItsName")}
        </p>
        <FileList title={msg("workspace.recent")} paths={known} statuses={statuses} onOpen={onOpen} />
        <FileList title={msg("workspace.changedHeading")} paths={changed.slice(0, MAX_CHANGED).map((item) => item.path)} statuses={statuses} onOpen={onOpen}>
          <button
            type="button"
            className="cursor-pointer rounded-sm font-normal text-primary outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring"
            onClick={onReview}
          >
            {changed.length > MAX_CHANGED ? msg("workspace.reviewAll", { value0: changed.length }) : msg("workspace.review")}
          </button>
        </FileList>
      </div>
    </div>
  );
}
