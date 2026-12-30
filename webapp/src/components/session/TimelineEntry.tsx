import { useTranslation } from "react-i18next";
import { isCompactionSummaryMessage } from "./timelineUnits";
import { createContext, memo, useContext, useId, useState, type JSX, type MouseEvent, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { runPath } from "./runActivity";
import { ChevronRightIcon, ReplyIcon, SearchIcon, SplitIcon } from "lucide-react";
import type { ImageAttachment, TimelineMessageItem } from "../../types";
import { Button } from "../ui/button";
import { HIGHLIGHT_COLORS, parsePromptHighlights } from "./promptHighlights";
import { SessionActionsContext } from "./sessionActions";
import { CopyShortcut } from "../shared/CopyShortcut";
import { sourceKey, type TurnEvidence } from "./turnEvidence";
import { AnswerEvidence, SourcePreview } from "./AnswerEvidence";
import { AnswerFence, AnswerStreaming, AnswerPlayback, useAnswerPlayback } from "./AnswerFence";
import { usePacedAnswer } from "./usePacedAnswer";
import { mendPreview } from "@/lib/markdownPreview";
import { MarkdownContent, MarkdownLink } from "../shared/MarkdownContent";
import { parseReplyMessage } from "../../lib/replySnippets";
import { parsePasteMessage } from "../../lib/pasteSnippets";
import { ImageLightbox } from "./ImageLightbox";
import { ReplySnippetCard } from "./ReplySnippetCard";
import { SentFileCard } from "./SentFileCard";
import { PasteSnippetCard } from "./PasteSnippetCard";
import { Separator } from "../ui/separator";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";
import { useSkillCatalog } from "../../hooks/useSkillCatalog";
import { cn } from "@/lib/utils";
import { workspaceMediaUrl } from "../../api";
import { workspaceMediaKind } from "./WorkspaceMediaPreview";
import { OpenWorkspaceFileLinkContext, WorkspaceRootContext, workspaceFileTargetForLink } from "./workspaceFileLinks";

const emptyFiles = new Set<string>();

function AssistantImage({ src, alt, title }: { src?: string; alt?: string; title?: string }) {
  const { t: msg } = useTranslation("ui");
  const [failedSrc, setFailedSrc] = useState<string>();
  const folder = useContext(WorkspaceRootContext);
  const target = src && !src.startsWith("/")
    ? workspaceFileTargetForLink(src, window.location.origin, emptyFiles)
    : null;
  if (!target || workspaceMediaKind(target.path) !== "image") {
    return <img src={src} alt={alt} title={title} />;
  }
  const url = workspaceMediaUrl(folder, target.path);
  if (failedSrc === url) return <span>{msg("session.imageUnavailable")} {alt || target.path}</span>;
  return (
    <img src={url} alt={alt} title={title} className="h-auto max-w-full" onError={() => setFailedSrc(url)} />
  );
}

const CitationSources = createContext<TurnEvidence["sources"] | undefined>(undefined);

function AssistantLink({ href, children, title }: { href?: string; children?: ReactNode; title?: string }) {
  const source = useContext(CitationSources)?.get(sourceKey(href) ?? "");
  if (!source) return <MarkdownLink href={href} title={title}>{children}</MarkdownLink>;
  return (
    <SourcePreview source={source}>
      <a href={href} title={title} target="_blank" rel="noopener noreferrer" data-inline-citation
        className="text-usage-blue underline decoration-dotted underline-offset-4 hover:decoration-solid">{children}</a>
    </SourcePreview>
  );
}

const assistantComponents = { img: AssistantImage, pre: AnswerFence, a: AssistantLink };

type RoleClass = "user" | "error" | "notice" | "debug" | "assistant";

const CONTENT_ROLE_CLASSES: Record<RoleClass, string> = {
  // Same frame and text edge as the composer, where the prompt was written.
  user: "relative rounded-lg bg-card py-2.5 pr-10 pl-10 text-sm leading-relaxed ring-1 ring-border",
  // Reaches into the gutter, or it would clip the markers of long numbered lists.
  assistant: "-ml-3 overflow-x-auto pl-3 text-sm leading-relaxed text-foreground",
  error: "rounded-sm bg-destructive/10 px-4 py-3 text-sm text-destructive",
  notice: "py-1 text-xs text-muted-foreground",
  debug: "rounded-sm bg-muted px-3 py-2 font-mono text-xs text-muted-foreground",
};

const USER_TEXT_COLLAPSE_CHARACTER_THRESHOLD = 700;
const USER_TEXT_COLLAPSE_LINE_THRESHOLD = 8;

function renderUserTextNodes(
  content: string,
  filePaths: string[] | undefined,
  skillNames: Set<string>,
  openFile: ((path: string) => boolean) | null,
): ReactNode[] {
  const paths = new Set(filePaths?.filter(Boolean));
  const isShellMode = content.trimStart().startsWith("!");
  const segments = parsePromptHighlights(content, {
    skillNames, isFileKnown: path => paths.has(path), isShellMode,
  });
  const nodes: ReactNode[] = [];
  function file(text: string, path: string) {
    const props = { "data-special-tag": "file", title: path };
    return openFile ? (
      <button
        {...props}
        key={nodes.length}
        type="button"
        className={cn(HIGHLIGHT_COLORS.mention, "inline cursor-pointer text-left hover:underline focus-visible:underline")}
        onClick={() => openFile(path.split("/").map(encodeURIComponent).join("/"))}
      >
        {text}
      </button>
    ) : (
      <span {...props} key={nodes.length} className={HIGHLIGHT_COLORS.mention}>{text}</span>
    );
  }
  // Saved messages can contain resolved paths without the original @ prefix.
  const sortedPaths = Array.from(paths).sort((a, b) => b.length - a.length);
  for (const { kind, text } of segments) {
    if (kind === "mention") {
      nodes.push(file(text, text.slice(1).replaceAll("\\ ", " ")));
    } else if (kind !== "text") {
      nodes.push(<span key={nodes.length} data-special-tag={kind} className={HIGHLIGHT_COLORS[kind]}>{text}</span>);
    } else if (isShellMode || !paths.size) {
      nodes.push(text);
    } else {
      let cursor = 0;
      while (cursor < text.length) {
        let next = text.length;
        let match = "";
        for (const path of sortedPaths) {
          const index = text.indexOf(path, cursor);
          if (index >= 0 && index < next) {
            next = index;
            match = path;
          }
        }
        nodes.push(text.slice(cursor, next));
        if (match) nodes.push(file(match, match));
        cursor = next + match.length;
      }
    }
  }
  return nodes;
}

function isLongUserContent(content: string): boolean {
  return (
    content.length > USER_TEXT_COLLAPSE_CHARACTER_THRESHOLD
    || content.split(/\r\n|\r|\n/).length > USER_TEXT_COLLAPSE_LINE_THRESHOLD
  );
}

function splitAttachments(images: ImageAttachment[] = [], uploads: ImageAttachment[] = []) {
  const imageAttachments = [...images];
  const files: ImageAttachment[] = [];
  for (const file of uploads) {
    if (file.preview_url && file.mime_type.startsWith("image/")) imageAttachments.push(file);
    else files.push(file);
  }
  return { imageAttachments, files };
}

function UserMessageContent({
  content,
  filePaths,
  imageAttachments: images,
  fileAttachments,
  skillNames,
  collapsible,
}: {
  content: string;
  filePaths: string[] | undefined;
  fileAttachments: ImageAttachment[] | undefined;
  imageAttachments: ImageAttachment[] | undefined;
  skillNames: Set<string>;
  collapsible: boolean;
}): JSX.Element {
  const { t: msg } = useTranslation("ui");
  const { imageAttachments, files } = splitAttachments(images, fileAttachments);
  const parsedPaste = parsePasteMessage(content);
  const parsedReply = parseReplyMessage(parsedPaste.text);
  content = parsedReply.text;
  const hasText = content.trim().length > 0;
  const canCollapse = collapsible && hasText && isLongUserContent(content);
  const [expanded, setExpanded] = useState(false);
  const [previewIndex, setPreviewIndex] = useState<number | null>(null);
  const textId = useId();
  const openFile = useContext(OpenWorkspaceFileLinkContext);
  const nodes = collapsible && hasText
    ? renderUserTextNodes(content, filePaths, skillNames, canCollapse && !expanded ? null : openFile)
    : content;

  return (
    <>
      {files.length > 0 && (
        <div className="mb-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
          {files.map((file) => <SentFileCard key={file.upload_id} file={file} />)}
        </div>
      )}
      {imageAttachments.length > 0 ? (
        <div className="mb-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
          {imageAttachments.map((attachment, index) => (
            <Tooltip key={attachment.upload_id}>
              <TooltipTrigger asChild>
                <a
                  className="flex min-w-0 cursor-zoom-in flex-col gap-2 rounded-md border border-primary/30 bg-background p-2 text-inherit"
                  aria-label={msg("common.preview", { value0: attachment.name })}
                  onClick={(event) => {
                    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
                    event.preventDefault();
                    setPreviewIndex(index);
                  }}
                  href={attachment.preview_url}
                  target="_blank"
                  rel="noreferrer"
                >
                  <img
                    className="block max-h-96 w-full rounded-sm bg-muted object-contain"
                    src={attachment.preview_url}
                    alt={attachment.name}
                  />
                  <span className="block max-w-full truncate text-xs text-muted-foreground">{attachment.name}</span>
                </a>
              </TooltipTrigger>
              <TooltipContent>{attachment.name}</TooltipContent>
            </Tooltip>
          ))}
          {previewIndex !== null && (
            <ImageLightbox
              images={imageAttachments.map(({ name, preview_url }) => ({ name, src: preview_url }))}
              index={previewIndex}
              onIndexChange={setPreviewIndex}
              onClose={() => setPreviewIndex(null)}
            />
          )}
        </div>
      ) : null}
      {parsedReply.snippets.length > 0 || parsedPaste.snippets.length > 0 ? (
        <div className="mb-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
          {parsedReply.snippets.map((snippet, index) => (
            <ReplySnippetCard key={`reply-${index}`} quote={snippet.quote} comment={snippet.comment} />
          ))}
          {parsedPaste.snippets.map((snippet, index) => (
            <PasteSnippetCard key={`paste-${index}`} content={snippet} />
          ))}
        </div>
      ) : null}
      {hasText ? (
        <p
          id={canCollapse ? textId : undefined}
          className={cn(
            "m-0 wrap-anywhere whitespace-pre-wrap",
            canCollapse && !expanded && "max-h-48 overflow-hidden mask-b-from-60%",
          )}
          data-user-text
          data-collapsed={canCollapse && !expanded ? "true" : undefined}
        >
          {nodes}
        </p>
      ) : null}
      {canCollapse ? (
        <div className="mt-2 flex justify-end">
          <Button
            type="button"
            variant="ghost"
            size="xs"
            aria-controls={textId}
            aria-expanded={expanded}
            aria-label={expanded ? msg("session.collapseUserInput") : msg("session.showFullUserInput")}
            onClick={() => setExpanded((current) => !current)}
          >
            {expanded ? msg("session.collapseInput") : msg("session.showFullInput")}
          </Button>
        </div>
      ) : null}
    </>
  );
}

function subAgentHeaderName(title: string | undefined): string | undefined {
  return title?.split("·", 1)[0]?.trim() || title;
}

function TurnActions({ item, entryRole, onForkMessage }: {
  item: TimelineMessageItem;
  entryRole: RoleClass;
  onForkMessage?: (messageId: string) => void;
}) {
  const { t: msg } = useTranslation("ui");
  const actions = useContext(SessionActionsContext);
  const canCopyTurn = item.role === "user" || item.role === "assistant";
  const canFork =
    onForkMessage
    && item.messageId
    && !item.subAgentId
    && item.role === "assistant";
  const turnCopyAction = canCopyTurn ? (
    <CopyShortcut
      text={item.content}
      variant="ghost"
      size="icon-xs"
      ariaLabel={msg("session.copyTurn")}
    />
  ) : null;
  const forkAction = canFork ? (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="icon-xs"
          aria-label={msg("session.forkConversation")}
          onClick={() => onForkMessage(item.messageId!)}
        >
          <SplitIcon className="rotate-180" />
        </Button>
      </TooltipTrigger>
      <TooltipContent>{msg("session.forkConversation")}</TooltipContent>
    </Tooltip>
  ) : null;
  return turnCopyAction || forkAction ? (
    <div
      className={cn(
        "z-10 flex gap-1 text-muted-foreground transition-opacity pointer-fine:pointer-events-none pointer-fine:opacity-0 group-focus-within/entry:pointer-events-auto group-focus-within/entry:opacity-100 group-hover/entry:pointer-events-auto group-hover/entry:opacity-100",
        entryRole === "user" ? "absolute top-2 right-2" : "mt-1 -ml-1.5 pointer-fine:absolute pointer-fine:top-full pointer-fine:mt-0",
      )}
      data-timeline-actions
    >
      {turnCopyAction}
      {actions && entryRole === "assistant" && item.content.trim() ? (
        <Tooltip>
          <TooltipTrigger asChild>
            <Button
              type="button"
              variant="ghost"
              size="icon-xs"
              aria-label={msg("session.replyToTurn")}
              onClick={event => actions.reply(item.content, event.currentTarget)}
            >
              <ReplyIcon />
            </Button>
          </TooltipTrigger>
          <TooltipContent>{msg("session.replyToTurn")}</TooltipContent>
        </Tooltip>
      ) : null}
      {forkAction}
      {entryRole === "assistant" && item.turnRunId && !item.subAgentId && !isCompactionSummaryMessage(item) && (
        <Tooltip>
          <TooltipTrigger asChild>
            <Button asChild variant="ghost" size="icon-xs">
              <Link to={runPath(item.turnRunId)} aria-label={msg("runAnalysis.open")}>
                <SearchIcon aria-hidden="true" />
              </Link>
            </Button>
          </TooltipTrigger>
          <TooltipContent>{msg("runAnalysis.open")}</TooltipContent>
        </Tooltip>
      )}
    </div>
  ) : null;
}

function MessageMarkdown({ item, streaming, evidence }: {
  item: TimelineMessageItem;
  streaming: boolean;
  evidence?: TurnEvidence;
}) {
  const assistant = item.role === "assistant";
  const { limit, playback } = useAnswerPlayback(streaming && assistant);
  // Actions and the final render always use the source.
  const visible = usePacedAnswer(item.content, limit, !!playback);
  const catchingUp = visible.length < Math.min(limit, item.content.length);
  const preview = catchingUp || (streaming && item.transient && assistant);
  const content = preview ? mendPreview(visible) : visible;
  return (
    <AnswerPlayback value={playback}>
      <AnswerStreaming value={streaming || catchingUp}>
        <CitationSources value={evidence?.sources}>
          <MarkdownContent
            content={content}
            streaming={preview}
            incremental={assistant}
            copyable={assistant}
            components={assistant ? assistantComponents : undefined}
          />
        </CitationSources>
      </AnswerStreaming>
    </AnswerPlayback>
  );
}

function MessageEntry({ item, skillNames, streaming, evidence, subAgentBanner, onForkMessage }: {
  item: TimelineMessageItem;
  skillNames: Set<string>;
  streaming: boolean;
  evidence?: TurnEvidence;
  subAgentBanner: ReactNode;
  onForkMessage?: (messageId: string) => void;
}) {
  const { t: msg } = useTranslation("ui");
  const openWorkspaceFileLink = useContext(OpenWorkspaceFileLinkContext);
  const handleAssistantContentClick = (event: MouseEvent<HTMLDivElement>) => {
    if (event.defaultPrevented || event.button !== 0
      || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
    const anchor = event.target instanceof Element ? event.target.closest("a[href]") : null;
    const href = anchor?.getAttribute("href");
    if (href && openWorkspaceFileLink?.(href)) event.preventDefault();
  };

  if (item.role === "assistant" && item.content.trim() === "[compacted context]") {
    return (
      <div
        className="flex w-full animate-in flex-col items-center gap-1 fade-in"
        data-timeline-entry="compaction"
        data-timeline-item-id={item.itemId}
      >
        <Separator />
        <span className="text-xs text-muted-foreground" data-compaction-label>{msg("session.compactedContext")}</span>
      </div>
    );
  }

  const entryRole: RoleClass =
    item.role === "user" ? "user"
    : item.role === "error" ? "error"
    : item.role === "notice" ? "notice"
    : item.role === "debug" ? "debug"
    : "assistant";

  const entry = (
    <div
      className="group/entry relative min-w-0 data-run-target:rounded-md data-run-target:ring-2 data-run-target:ring-ring/60 data-run-target:ring-offset-4 data-run-target:ring-offset-background"
      data-timeline-entry={entryRole}
      data-timeline-item-id={item.itemId}
    >
      {subAgentBanner}
      <div
        className={CONTENT_ROLE_CLASSES[entryRole]}
        data-timeline-content
        onClick={item.role === "assistant" && openWorkspaceFileLink ? handleAssistantContentClick : undefined}
      >
        {entryRole === "user" ? (
          <ChevronRightIcon aria-hidden="true" className="absolute top-3.5 left-5 size-3.5 -translate-x-1/2 text-primary" />
        ) : null}
        {item.markdown && entryRole !== "user" ? (
          <MessageMarkdown item={item} streaming={streaming} evidence={evidence} />
        ) : (
          <UserMessageContent
            content={item.content}
            filePaths={item.role === "user" ? item.filePaths : undefined}
            fileAttachments={item.role === "user" ? item.fileAttachments : undefined}
            imageAttachments={item.role === "user" ? item.imageAttachments : undefined}
            skillNames={skillNames}
            collapsible={item.role === "user"}
          />
        )}
      </div>
      {evidence && <AnswerEvidence evidence={evidence} />}
      <TurnActions item={item} entryRole={entryRole} onForkMessage={onForkMessage} />
    </div>
  );

  if (isCompactionSummaryMessage(item)) {
    return (
      <>
        {entry}
        <div className="flex w-full flex-col items-center" data-timeline-entry="compaction-summary-end">
          <Separator />
        </div>
      </>
    );
  }

  return entry;
}

/** One message of the transcript. */
export const TimelineEntry = memo(function TimelineEntry({
  item,
  subAgentTitle,
  subAgentStatus,
  streaming = false,
  onForkMessage,
  evidence,
}: {
  item: TimelineMessageItem;
  evidence?: TurnEvidence;
  streaming?: boolean;
  subAgentTitle?: string;
  subAgentStatus?: string;
  onForkMessage?: (messageId: string) => void;
}) {
  const skillNames = useSkillCatalog();
  const subAgentName = subAgentHeaderName(subAgentTitle);
  const subAgentBanner =
    subAgentName || subAgentStatus ? (
      <div className="mb-1 flex items-center gap-2 font-mono text-xs text-muted-foreground">
        <span
          className={cn(
            "size-1.5 shrink-0 rounded-full",
            subAgentStatus === "running" ? "animate-pulse bg-primary" : "bg-muted-foreground",
          )}
          data-subagent-status={subAgentStatus === "running" ? "running" : "done"}
        />
        <span>{subAgentName ?? "sub_agent"}</span>
      </div>
    ) : null;
  return (
    <MessageEntry
      skillNames={skillNames}
      item={item}
      streaming={streaming}
      evidence={evidence}
      subAgentBanner={subAgentBanner}
      onForkMessage={onForkMessage}
    />
  );
});
