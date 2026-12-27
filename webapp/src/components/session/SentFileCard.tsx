import { useTranslation } from "react-i18next";
import { useState } from "react";
import { DownloadIcon, FileIcon } from "lucide-react";
import type { ImageAttachment } from "../../types";
import { Attachment } from "../ui/attachment";
import { Button } from "../ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "../ui/dialog";

export function SentFileCard({ file }: { file: ImageAttachment }) {
  const { t: msg } = useTranslation("ui");
  const [open, setOpen] = useState(false);
  const { name, preview_url: url, mime_type: mime, byte_count: bytes } = file;
  const size = bytes < 1024 ? msg("session.b", { value0: bytes }) : msg("common.kb", { value0: Math.round(bytes / 1024) });
  const previewable = url && mime !== "application/octet-stream";
  return (
    <Attachment>
      <button
        type="button"
        className="flex min-w-0 flex-1 items-center gap-2 rounded-sm p-1 text-left enabled:cursor-pointer enabled:hover:bg-hover focus-visible:ring-2 focus-visible:ring-ring"
        aria-label={previewable ? msg("common.preview", { value0: name }) : name}
        disabled={!previewable}
        onClick={() => setOpen(true)}
      >
        <FileIcon aria-hidden className="size-5 shrink-0 text-muted-foreground" />
        <span className="min-w-0 text-xs">
          <span className="block truncate" title={name}>{name}</span>
          <span className="text-muted-foreground">{url ? size : msg("session.fileExpired")}</span>
        </span>
      </button>
      {url && <Button asChild variant="ghost" size="icon-xs">
        <a href={`${url}?download=true`} aria-label={msg("session.download", { value0: name })} download={name}><DownloadIcon /></a>
      </Button>}
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="sm:max-w-3xl">
          <DialogHeader>
            <DialogTitle className="wrap-anywhere">{name}</DialogTitle>
            <DialogDescription>{size}</DialogDescription>
          </DialogHeader>
          {mime.startsWith("video/") ? <video controls src={url} className="max-h-96 w-full" />
            : mime.startsWith("audio/") ? <audio controls src={url} className="w-full" />
            : <iframe title={name} src={url} className="h-96 w-full rounded-md border" />}
        </DialogContent>
      </Dialog>
    </Attachment>
  );
}
