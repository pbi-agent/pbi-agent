import type { JSX } from "react";
import { MessageSquareQuoteIcon } from "lucide-react";
import { Attachment, AttachmentRemove } from "../ui/attachment";

export function ReplySnippetCard({
  quote,
  comment,
  onRemove,
}: {
  quote: string;
  comment: string;
  onRemove?: () => void;
}): JSX.Element {
  return (
    <Attachment layout="stack" data-testid="reply-snippet-card">
      <div className="flex min-h-5 items-center gap-1 text-xs text-muted-foreground">
        <MessageSquareQuoteIcon aria-hidden="true" className="size-3.5" />
        <span className="font-medium">Reply</span>
        {onRemove ? (
          <AttachmentRemove className="ml-auto" label="Remove reply snippet" onRemove={onRemove} />
        ) : null}
      </div>
      <blockquote className="m-0 line-clamp-4 border-l-2 border-border pl-2 text-xs wrap-anywhere whitespace-pre-wrap text-muted-foreground">{quote}</blockquote>
      <p className="m-0 text-sm wrap-anywhere whitespace-pre-wrap">{comment}</p>
    </Attachment>
  );
}
