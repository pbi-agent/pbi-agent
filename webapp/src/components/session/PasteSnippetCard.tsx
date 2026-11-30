import { useState, type JSX } from "react";
import { ClipboardPasteIcon, XIcon } from "lucide-react";
import { describePasteSnippet, formatPasteSnippetSize } from "../../lib/pasteSnippets";
import { Button } from "../ui/button";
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
  const [open, setOpen] = useState(false);
  const summary = describePasteSnippet(content);
  const size = formatPasteSnippetSize(summary);

  return (
    <div
      className="flex min-w-0 items-start gap-1 rounded-md border border-border bg-card p-1 text-left text-card-foreground"
      data-testid="paste-snippet-card"
    >
      <button
        type="button"
        className="flex min-w-0 flex-1 cursor-pointer flex-col gap-1 rounded-sm p-1 text-left outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring"
        onClick={() => setOpen(true)}
        aria-label="View pasted text"
      >
        <span className="flex min-h-5 items-center gap-1 text-xs text-muted-foreground">
          <ClipboardPasteIcon aria-hidden="true" className="size-3.5" />
          <span className="font-medium">Pasted text</span>
          <span className="truncate" data-paste-snippet-size>{size}</span>
        </span>
        <span className="block truncate font-mono text-xs" data-paste-snippet-preview>{summary.preview}</span>
      </button>
      {onRemove ? (
        <Button
          type="button"
          variant="ghost"
          size="icon-xs"
          onClick={onRemove}
          aria-label="Remove pasted text"
        >
          <XIcon aria-hidden="true" />
        </Button>
      ) : null}
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="sm:max-w-3xl">
          <DialogHeader>
            <DialogTitle>Pasted text</DialogTitle>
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
    </div>
  );
}
