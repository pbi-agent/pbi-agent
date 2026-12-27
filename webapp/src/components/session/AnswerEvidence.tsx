import { useTranslation } from "react-i18next";
import { useContext, type ReactElement, type ReactNode } from "react";
import { ChevronRightIcon, ExternalLinkIcon, FilesIcon, GlobeIcon } from "lucide-react";
import { HoverCard, HoverCardContent, HoverCardTrigger } from "../ui/hover-card";
import { OpenWorkspaceFileLinkContext } from "./workspaceFileLinks";
import type { Source, TurnEvidence } from "./turnEvidence";

export function SourcePreview({ source, children }: { source: Source; children: ReactElement }) {
  return (
    <HoverCard openDelay={200}>
      <HoverCardTrigger asChild>{children}</HoverCardTrigger>
      <HoverCardContent collisionPadding={12} className="max-w-(--radix-hover-card-content-available-width)">
        <div className="flex flex-col gap-1 wrap-anywhere">
          <span className="text-xs text-muted-foreground">{source.domain}</span>
          <strong className="line-clamp-2">{source.title}</strong>
          {source.snippet && <p className="line-clamp-5 text-xs text-muted-foreground">{source.snippet}</p>}
        </div>
      </HoverCardContent>
    </HoverCard>
  );
}

function Disclosure({ title, icon, children }: { title: string; icon: ReactNode; children: ReactNode }) {
  return (
    <details className="group/evidence text-muted-foreground">
      <summary className="flex w-fit cursor-pointer list-none items-center gap-1.5 py-1 text-xs hover:text-foreground">
        {icon}{title}<ChevronRightIcon className="size-3 transition-transform group-open/evidence:rotate-90" />
      </summary>
      <ul className="my-1 flex max-h-60 flex-col gap-2 overflow-auto border-l pl-3 text-sm">{children}</ul>
    </details>
  );
}

export function AnswerEvidence({ evidence }: { evidence: TurnEvidence }) {
  const { t: msg } = useTranslation("ui");
  const open = useContext(OpenWorkspaceFileLinkContext);
  return (
    <div className="mt-2 flex min-w-0 flex-col gap-1">
      {evidence.files.size > 0 && (
        <Disclosure title={msg("session.filesEdited", { value0: evidence.files.size })} icon={<FilesIcon className="size-4" />}>
          {[...evidence.files].map(path => (
            <li className="font-mono text-xs wrap-anywhere" key={path}>{open ? (
              <button type="button" className="cursor-pointer text-left hover:underline"
                onClick={() => open(path.split("/").map(encodeURIComponent).join("/"), "diff")}>{path}</button>
            ) : path}</li>
          ))}
        </Disclosure>
      )}
      {evidence.sources.size > 0 && (
        <Disclosure title={msg("session.sources", { value0: evidence.sources.size })} icon={<GlobeIcon className="size-4" />}>
          {[...evidence.sources.values()].map(source => (
            <li key={source.url}>
              <SourcePreview source={source}>
                <a className="flex min-w-0 items-center gap-2 hover:text-foreground" href={source.url} target="_blank" rel="noopener noreferrer">
                  <span className="truncate text-foreground">{source.title}</span>
                  {source.title !== source.domain && <span className="max-w-1/3 truncate text-xs">{source.domain}</span>}
                  <ExternalLinkIcon className="size-3 shrink-0" aria-hidden="true" />
                </a>
              </SourcePreview>
            </li>
          ))}
        </Disclosure>
      )}
    </div>
  );
}
