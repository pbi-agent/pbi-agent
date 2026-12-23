import { createContext, memo, useContext, useId, useState, type JSX, type MouseEvent, type ReactNode } from "react";
import remend, { type RemendOptions } from "remend";
import { ChevronRightIcon, ReplyIcon, SplitIcon } from "lucide-react";
import type { ImageAttachment, TimelineItem, TimelineMessageItem } from "../../types";
import { Button } from "../ui/button";
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "../ui/collapsible";
import { HIGHLIGHT_COLORS, parsePromptHighlights } from "./promptHighlights";
import { SessionActionsContext } from "./sessionActions";
import { CopyShortcut } from "../shared/CopyShortcut";
import { sourceKey, type TurnEvidence } from "./turnEvidence";
import { AnswerEvidence, SourcePreview } from "./AnswerEvidence";
import { AnswerFence, AnswerSource } from "./AnswerFence";
import { MarkdownContent, MarkdownLink } from "../shared/MarkdownContent";
import { parseReplyMessage } from "../../lib/replySnippets";
import { parsePasteMessage } from "../../lib/pasteSnippets";
import { ImageLightbox } from "./ImageLightbox";
import { ReplySnippetCard } from "./ReplySnippetCard";
import { PasteSnippetCard } from "./PasteSnippetCard";
import { Separator } from "../ui/separator";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";
import { ToolResult } from "./ToolResult";
import { toolItemStatus } from "./toolStatus";
import { useSkillCatalog } from "../../hooks/useSkillCatalog";
import { Spinner } from "../ui/spinner";
import { cn } from "@/lib/utils";
import { workspaceMediaUrl } from "../../api";
import { workspaceMediaKind } from "./WorkspaceMediaPreview";
import { OpenWorkspaceFileLinkContext, workspaceFileTargetForLink } from "./workspaceFileLinks";

const emptyFiles = new Set<string>();

function AssistantImage({ src, alt, title }: { src?: string; alt?: string; title?: string }) {
  const [failedSrc, setFailedSrc] = useState<string>();
  const target = src && !src.startsWith("/")
    ? workspaceFileTargetForLink(src, window.location.origin, emptyFiles)
    : null;
  if (!target || workspaceMediaKind(target.path) !== "image") {
    return <img src={src} alt={alt} title={title} />;
  }
  const url = workspaceMediaUrl(target.path);
  if (failedSrc === url) return <span>Image unavailable: {alt || target.path}</span>;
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

const ENTRY_ROLE_CLASSES: Record<RoleClass, string> = {
  user: "max-w-3/4 self-end",
  assistant: "",
  error: "",
  notice: "self-center",
  debug: "",
};

const CONTENT_ROLE_CLASSES: Record<RoleClass, string> = {
  user: "rounded-lg rounded-br-sm border border-primary/30 bg-primary/10 px-5 py-3 text-sm leading-relaxed",
  assistant:
    "overflow-x-auto text-sm leading-relaxed text-foreground",
  error: "rounded-sm border-l-4 border-destructive bg-destructive/10 px-4 py-3 text-sm text-destructive",
  notice: "px-3 py-1 text-center text-xs text-muted-foreground",
  debug: "rounded-sm bg-muted px-3 py-2 font-mono text-xs text-muted-foreground",
};

const THINKING_BODY_CLASSES =
  "rounded-sm bg-muted/50 px-5 py-4 text-sm leading-relaxed text-muted-foreground";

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

function UserMessageContent({
  content,
  filePaths,
  imageAttachments,
  skillNames,
  collapsible,
}: {
  content: string;
  filePaths: string[] | undefined;
  imageAttachments: ImageAttachment[] | undefined;
  skillNames: Set<string>;
  collapsible: boolean;
}): JSX.Element {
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
      {imageAttachments && imageAttachments.length > 0 ? (
        <div className="mb-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
          {imageAttachments.map((attachment, index) => (
            <Tooltip key={attachment.upload_id}>
              <TooltipTrigger asChild>
                <a
                  className="flex min-w-0 cursor-zoom-in flex-col gap-2 rounded-md border border-primary/30 bg-background p-2 text-inherit"
                  aria-label={`Preview ${attachment.name}`}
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
            aria-label={expanded ? "Collapse user input" : "Show full user input"}
            onClick={() => setExpanded((current) => !current)}
          >
            {expanded ? "Collapse input" : "Show full input"}
          </Button>
        </div>
      ) : null}
    </>
  );
}

function subAgentHeaderName(title: string | undefined): string | undefined {
  return title?.split("·", 1)[0]?.trim() || title;
}

function isCompactionSummaryMessage(item: TimelineMessageItem): boolean {
  return item.role === "assistant"
    && item.content.trimStart().startsWith("[compacted context — reference only]");
}

function TurnActions({ item, entryRole, onForkMessage }: {
  item: TimelineMessageItem;
  entryRole: RoleClass;
  onForkMessage?: (messageId: string) => void;
}) {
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
      ariaLabel="Copy turn"
    />
  ) : null;
  const forkAction = canFork ? (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="icon-sm"
          aria-label="Fork conversation"
          onClick={() => onForkMessage(item.messageId!)}
        >
          <SplitIcon className="rotate-180" />
        </Button>
      </TooltipTrigger>
      <TooltipContent>Fork conversation</TooltipContent>
    </Tooltip>
  ) : null;
  return turnCopyAction || forkAction ? (
    <div
      className={cn(
        "mt-1 flex gap-1 text-muted-foreground transition-opacity pointer-fine:pointer-events-none pointer-fine:opacity-0 group-focus-within/entry:pointer-events-auto group-focus-within/entry:opacity-100 group-hover/entry:pointer-events-auto group-hover/entry:opacity-100",
        entryRole === "user" ? "justify-end" : "justify-start",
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
              size="icon-sm"
              aria-label="Reply to turn"
              onClick={event => actions.reply(item.content, event.currentTarget)}
            >
              <ReplyIcon />
            </Button>
          </TooltipTrigger>
          <TooltipContent>Reply to turn</TooltipContent>
        </Tooltip>
      ) : null}
      {forkAction}
    </div>
  ) : null;
}

const PREVIEW_REPAIR: RemendOptions = {
  linkMode: "text-only",
  // Would hide everything after a literal `<x` until a `>` arrives.
  htmlTags: false,
  katex: false,
  pendingInlineMarkers: true,
  // Link repair also emits image placeholders; hold images back until complete.
  handlers: [{
    name: "pending-image",
    priority: 25,
    handle: text => text.replace(/!\[(?:(?!!\[)[\s\S])*\]\(streamdown:incomplete-image\)$/, ""),
  }],
};

// Mend only the trailing prose block. Never synthesize a fence closer or alter
// code, including indented code, or the offsets of the source before it.
function mendPreview(source: string) {
  if (/```|~~~/.test(source)) return source;
  const head = /^[\s\S]*\n[ \t]*\r?\n/.exec(source)?.[0] ?? "";
  const tail = source.slice(head.length);
  if (/^(?: {0,3}#{1,6}[ \t][^\n]*\n)*(?: {4}| {0,3}\t)/.test(tail)) return source;
  return head + remend(tail, PREVIEW_REPAIR);
}

function MessageMarkdown({ item, streaming, evidence }: {
  item: TimelineMessageItem;
  streaming: boolean;
  evidence?: TurnEvidence;
}) {
  const assistant = item.role === "assistant";
  const preview = streaming && item.transient && assistant;
  // Actions and the final render always use the source.
  const content = preview ? mendPreview(item.content) : item.content;
  return (
    <AnswerSource value={{ content, streaming }}>
      <CitationSources value={evidence?.sources}>
        <MarkdownContent
          content={content}
          streaming={preview}
          copyable={assistant}
          components={assistant ? assistantComponents : undefined}
        />
      </CitationSources>
    </AnswerSource>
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
        <span className="text-xs text-muted-foreground" data-compaction-label>compacted context</span>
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
      className={cn("group/entry", entryRole !== "assistant" && "animate-in fade-in", ENTRY_ROLE_CLASSES[entryRole])}
      data-timeline-entry={entryRole}
      data-timeline-item-id={item.itemId}
    >
      {subAgentBanner}
      <div
        className={CONTENT_ROLE_CLASSES[entryRole]}
        data-timeline-content
        onClick={item.role === "assistant" && openWorkspaceFileLink ? handleAssistantContentClick : undefined}
      >
        {item.markdown && entryRole !== "user" ? (
          <MessageMarkdown item={item} streaming={streaming} evidence={evidence} />
        ) : (
          <UserMessageContent
            content={item.content}
            filePaths={item.role === "user" ? item.filePaths : undefined}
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

export const TimelineEntry = memo(function TimelineEntry({
  item,
  subAgentTitle,
  subAgentStatus,
  streaming = false,
  bare = false,
  closeSignal = null,
  onForkMessage,
  evidence,
}: {
  evidence?: TurnEvidence;
  item: TimelineItem;
  streaming?: boolean;
  subAgentTitle?: string;
  subAgentStatus?: string;
  /**
   * When true, the entry renders without its own collapsible/header chrome.
   * Used by SessionTimeline when several tool/thinking items are coalesced
   * into a single outer Collapsible.
   */
  bare?: boolean;
  /** Session timeline signal that closes open details when the final answer arrives. */
  closeSignal?: string | null;
  onForkMessage?: (messageId: string) => void;
}) {
  const skillNames = useSkillCatalog();
  const [thinkingCollapsedState, setThinkingCollapsedState] = useState({
    collapsed: true,
    closeSignal,
  });
  const thinkingCollapsed =
    thinkingCollapsedState.closeSignal === closeSignal
      ? thinkingCollapsedState.collapsed
      : true;
  const [toolGroupOpenState, setToolGroupOpenState] = useState({
    open: false,
    closeSignal,
  });
  const toolGroupOpen =
    toolGroupOpenState.closeSignal === closeSignal
      ? toolGroupOpenState.open
      : false;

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

  if (item.kind === "message") {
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
  }

  if (item.kind === "thinking") {
    if (bare) {
      return (
        <div
          className="m-0 animate-in fade-in"
          data-timeline-entry="thinking"
          data-bare="true"
          data-timeline-item-id={item.itemId}
        >
          {subAgentBanner}
          <div className="mb-1 text-xs font-medium text-muted-foreground">{item.title}</div>
          <div className={THINKING_BODY_CLASSES}>
            <MarkdownContent content={item.content} />
          </div>
        </div>
      );
    }

    return (
      <div
        className="animate-in fade-in"
        data-timeline-entry="thinking"
        data-timeline-item-id={item.itemId}
      >
        {subAgentBanner}
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="w-full justify-start"
          aria-expanded={!thinkingCollapsed}
          onClick={() => setThinkingCollapsedState({
            collapsed: !thinkingCollapsed,
            closeSignal,
          })}
        >
          <ChevronRightIcon
            data-icon="inline-start"
            className={cn("transition-transform", !thinkingCollapsed && "rotate-90")}
          />
          <span>{item.title}</span>
        </Button>
        {!thinkingCollapsed ? (
          <div className={cn("mt-1", THINKING_BODY_CLASSES)}>
            <MarkdownContent content={item.content} />
          </div>
        ) : null}
      </div>
    );
  }

  // tool_group
  if (bare) {
    return (
      <div
        className="m-0 animate-in fade-in"
        data-timeline-entry="tool"
        data-bare="true"
        data-timeline-item-id={item.itemId}
      >
        {subAgentBanner}
        <div className="flex flex-col gap-2">
          {item.items.map((toolItem, index) => {
            const status = toolItemStatus(toolItem);
            return (
              <ToolResult
                key={`${item.itemId}-${index}`}
                metadata={toolItem.metadata}
                text={toolItem.text}
                running={status === "running"}
              />
            );
          })}
        </div>
      </div>
    );
  }

  return (
    <div
      className="animate-in fade-in"
      data-timeline-entry="tool"
      data-timeline-item-id={item.itemId}
    >
      {subAgentBanner}
      <Collapsible
        open={toolGroupOpen}
        onOpenChange={(nextOpen) => setToolGroupOpenState({ open: nextOpen, closeSignal })}
      >
        <CollapsibleTrigger asChild>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="group/tool-trigger w-full justify-start"
          >
            <ChevronRightIcon
              data-icon="inline-start"
              className="transition-transform group-data-[state=open]/tool-trigger:rotate-90"
            />
            <span>{item.label}</span>
            {item.status === "running" ? (
              <Spinner className="ml-auto" aria-label="running" />
            ) : null}
          </Button>
        </CollapsibleTrigger>
        <CollapsibleContent>
          <div className="mt-1 flex flex-col gap-2">
            {item.items.map((toolItem, index) => {
              const status = toolItemStatus(toolItem);
              return (
                <ToolResult
                  key={`${item.itemId}-${index}`}
                  metadata={toolItem.metadata}
                  text={toolItem.text}
                  running={status === "running"}
                />
              );
            })}
          </div>
        </CollapsibleContent>
      </Collapsible>
    </div>
  );
});
