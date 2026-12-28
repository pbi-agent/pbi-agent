import { useTranslation } from "react-i18next";
import { useContext, useState, type JSX } from "react";
import { MessageSquareQuoteIcon, PencilIcon } from "lucide-react";
import { formatLocation, parseCodeQuote, type CodeQuote } from "@/lib/codeQuote";
import { Button } from "../ui/button";
import { ReplyCommentEditor } from "./ReplyCommentEditor";
import { Attachment, AttachmentRemove } from "../ui/attachment";
import { OpenWorkspaceFileLinkContext } from "./workspaceFileLinks";

/** File and lines of a comment. It leads back to them. */
function QuoteLocation({ quote }: { quote: CodeQuote }) {
  const open = useContext(OpenWorkspaceFileLinkContext);
  const location = formatLocation(quote);
  const label = <span dir="rtl" className="block truncate"><bdi dir="ltr">{location}</bdi></span>;
  if (!open) return <span className="min-w-0">{label}</span>;
  const { path, lines } = quote;
  return (
    <button
      type="button"
      title={location}
      className="min-w-0 cursor-pointer rounded-sm text-primary outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring"
      onClick={() => open(formatLocation({ path: path.split("/").map(encodeURIComponent).join("/"), lines }))}
    >
      {label}
    </button>
  );
}

export function ReplySnippetCard({
  quote,
  comment,
  onEdit,
  onReturnToComposer,
  onRemove,
}: {
  quote: string;
  comment: string;
  onReturnToComposer?: () => void;
  onEdit?: (comment: string) => void;
  onRemove?: () => void;
}): JSX.Element {
  const { t: msg } = useTranslation("ui");
  const code = parseCodeQuote(quote);
  const [editing, setEditing] = useState(false);
  const editLabel = msg("session.editReplyComment");
  return (
    <Attachment layout="stack" data-testid="reply-snippet-card">
      <div className="flex min-h-5 min-w-0 items-center gap-1 text-xs text-muted-foreground">
        <MessageSquareQuoteIcon aria-hidden="true" className="size-3.5 shrink-0" />
        {code ? <QuoteLocation quote={code} /> : <span className="font-medium">{msg("session.reply")}</span>}
        {onRemove ? (
          <div className="ml-auto flex items-center">
            {onEdit && !editing && (
              <Button type="button" size="icon-xs" variant="ghost" title={editLabel} aria-label={editLabel} onClick={() => setEditing(true)}>
                <PencilIcon />
              </Button>
            )}
            <AttachmentRemove label={msg("session.removeReplySnippet")} onRemove={onRemove} />
          </div>
        ) : null}
      </div>
      {code ? (
        <pre className="m-0 line-clamp-4 border-l-2 border-border pl-2 font-mono text-xs wrap-anywhere whitespace-pre-wrap text-muted-foreground">{code.text}</pre>
      ) : (
        <blockquote className="m-0 line-clamp-4 border-l-2 border-border pl-2 text-xs wrap-anywhere whitespace-pre-wrap text-muted-foreground">{quote}</blockquote>
      )}
      {onEdit && editing ? (
        <ReplyCommentEditor
          inline
          comment={comment}
          onEdit={onEdit}
          onBlur={() => setEditing(false)}
          onFinish={onReturnToComposer}
        />
      ) : onEdit ? (
        <button type="button" className="cursor-text text-left text-sm wrap-anywhere whitespace-pre-wrap" onClick={() => setEditing(true)}>
          {comment}
        </button>
      ) : (
        <p className="m-0 text-sm wrap-anywhere whitespace-pre-wrap">{comment}</p>
      )}
    </Attachment>
  );
}
