import { useTranslation } from "react-i18next";
import { countLabel } from "@/i18n/format";
import { cn } from "../../lib/utils";
import { Attachment, AttachmentRemove } from "../ui/attachment";
import { InputGroupAddon } from "../ui/input-group";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";
import { PasteSnippetCard } from "./PasteSnippetCard";
import { ReplyHighlights } from "./ReplyHighlights";
import { ReplySnippetCard } from "./ReplySnippetCard";
import { DRAFT_CONFLICT, NO_SPEECH, type ComposerEditor } from "./useComposerEditor";

export function ComposerAttachments({ editor }: { editor: ComposerEditor }) {
  const { t: msg } = useTranslation("ui");
  const {
    hasSnippets, replySnippets, setReplySnippets, pasteSnippets, setPasteSnippets,
    composerInputAvailable, textareaRef, attachmentMessage,
  } = editor;
  const { pendingImages, setPreviewIndex, removePendingImage } = editor.images;
  const attachmentStatus =
    attachmentMessage === NO_SPEECH ? msg("shared.noSpeech") :
    attachmentMessage === DRAFT_CONFLICT ? msg("shared.conflict") :
    attachmentMessage ??
    (pendingImages.length > 0
      ? countLabel(pendingImages.length, "attached")
      : null);

  return (
    <>
      {replySnippets.length > 0 && <ReplyHighlights editor={editor} />}
      {hasSnippets || pendingImages.length > 0 ? (
        <InputGroupAddon
          align="block-start"
          aria-label={msg("session.messageAttachments")}
          className="max-h-56 flex-wrap items-stretch overflow-y-auto select-text [&_[data-slot=attachment]]:basis-56 [&_[data-slot=attachment]]:grow"
        >
          {pasteSnippets.length > 0 ? (
            <div
              className="contents"
              role="group"
              aria-label={msg("session.pastedSnippets")}
            >
              {pasteSnippets.map((snippet) => (
                <PasteSnippetCard
                  key={snippet.id}
                  content={snippet.content}
                  onRemove={
                    composerInputAvailable
                      ? () => {
                        setPasteSnippets((current) => current.filter((item) => item.id !== snippet.id));
                        textareaRef.current?.focus();
                      }
                      : undefined
                  }
                />
              ))}
            </div>
          ) : null}
          {replySnippets.length > 0 ? (
            <div
              className="contents"
              role="group"
              aria-label={msg("session.replySnippets")}
            >
              {replySnippets.map((snippet) => (
                <ReplySnippetCard
                  key={snippet.id}
                  quote={snippet.quote}
                  comment={snippet.comment}
                  onReturnToComposer={() => textareaRef.current?.focus()}
                  onEdit={composerInputAvailable ? (comment) => {
                    setReplySnippets((current) => current.map((item) => item.id === snippet.id ? { ...item, comment } : item));
                  } : undefined}
                  onRemove={
                    composerInputAvailable
                      ? () => {
                        setReplySnippets((current) => current.filter((item) => item.id !== snippet.id));
                        textareaRef.current?.focus();
                      }
                      : undefined
                  }
                />
              ))}
            </div>
          ) : null}
          {pendingImages.length > 0 ? (
            <div
              className="contents"
              role="group"
              aria-label={msg("session.pendingFileAttachments")}
            >
              {pendingImages.map((image, index) => (
                <Attachment key={image.id}>
                  {image.previewUrl && <button
                    type="button"
                    aria-label={msg("common.preview", { value0: image.file.name })}
                    className="shrink-0 cursor-zoom-in rounded-sm focus-visible:ring-2 focus-visible:ring-ring"
                    onClick={() => setPreviewIndex(pendingImages.slice(0, index).filter((item) => item.previewUrl).length)}
                  >
                    <img
                      src={image.previewUrl}
                      alt={image.file.name}
                      className="size-10 rounded-sm bg-muted object-contain"
                    />
                  </button>}
                  <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                    <Tooltip>
                      <TooltipTrigger asChild>
                        <span className="block max-w-full truncate text-xs text-foreground">
                          {image.file.name}
                        </span>
                      </TooltipTrigger>
                      <TooltipContent>{image.file.name}</TooltipContent>
                    </Tooltip>
                    <span className="text-xs text-muted-foreground">
                      {Math.max(1, Math.round(image.file.size / 1024))} {msg("session.kb")}
                    </span>
                  </div>
                  <AttachmentRemove
                    onRemove={() => removePendingImage(image.id)}
                    label={msg("common.remove", { value0: image.file.name })}
                    disabled={!composerInputAvailable}
                  />
                </Attachment>
              ))}
            </div>
          ) : null}
        </InputGroupAddon>
      ) : null}
      {attachmentStatus ? (
        <div
          role="status"
          className={cn(
            "w-full px-3 text-xs",
            attachmentMessage ? "text-destructive" : "text-muted-foreground",
          )}
        >
          {attachmentStatus}
        </div>
      ) : null}
    </>
  );
}
