import { useTranslation } from "react-i18next";
import { useState, type JSX } from "react";
import { ClipboardPasteIcon } from "lucide-react";
import { describePasteSnippet, formatPasteSnippetSize } from "../../lib/pasteSnippets";
import { Attachment, AttachmentRemove } from "../ui/attachment";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "../ui/dialog";

export function PasteSnippetCard({
  content,
  onRemove,
}: {
  content: string;
  onRemove?: () => void;
}): JSX.Element {
  const { t: msg } = useTranslation("ui");
  const [open, setOpen] = useState(false);
  const summary = describePasteSnippet(content);
  const size = formatPasteSnippetSize(summary);

  return (
    <Attachment className="items-start" data-testid="paste-snippet-card">
      <button
        type="button"
        className="flex min-w-0 flex-1 cursor-pointer flex-col gap-1 rounded-sm p-1 text-left outline-none hover:bg-hover focus-visible:ring-2 focus-visible:ring-ring"
        onClick={() => setOpen(true)}
        aria-label={msg("session.viewPastedText")}
      >
        <span className="flex min-h-5 max-w-full items-center gap-1 text-xs text-muted-foreground">
          <ClipboardPasteIcon aria-hidden="true" className="size-3.5" />
          <span className="shrink-0 font-medium">{msg("session.pastedText")}</span>
          <span className="truncate" data-paste-snippet-size>{size}</span>
        </span>
        <span className="block max-w-full truncate font-mono text-xs" data-paste-snippet-preview>{summary.preview}</span>
      </button>
      {onRemove ? (
        <AttachmentRemove label={msg("session.removePastedText")} onRemove={onRemove} />
      ) : null}
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="sm:max-w-3xl">
          <DialogHeader>
            <DialogTitle>{msg("session.pastedText")}</DialogTitle>
            <DialogDescription>{size}</DialogDescription>
          </DialogHeader>
          <pre
            className="m-0 max-h-96 overflow-auto rounded-md border border-border bg-muted p-3 font-mono text-xs wrap-anywhere whitespace-pre-wrap text-foreground"
            data-testid="paste-snippet-full-text"
          >
            {content}
          </pre>
        </DialogContent>
      </Dialog>
    </Attachment>
  );
}
