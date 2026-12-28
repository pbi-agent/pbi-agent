import { Trash2Icon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type { ReplySnippet } from "../../lib/replySnippets";
import { Button } from "../ui/button";
import { ReplyCommentEditor } from "./ReplyCommentEditor";
import { Popover, PopoverAnchor, PopoverContent } from "../ui/popover";
import type { ComposerEditor } from "./useComposerEditor";

// A wrapped quote's bounding box includes unmarked text on the first and last lines.
function underPointer(event: MouseEvent, snippets: ReplySnippet[]) {
  const content = event.target instanceof Element && event.target.closest("[data-timeline-content]");
  if (!content) return;
  return snippets.find(({ range }) => {
    if (!range || !content.contains(range.startContainer)) return false;
    return Array.from(range.getClientRects()).some(({ left, right, top, bottom }) =>
      event.clientX >= left && event.clientX < right && event.clientY >= top && event.clientY < bottom,
    );
  });
}

export function ReplyHighlights({ editor }: { editor: ComposerEditor }) {
  const { t: msg } = useTranslation("ui");
  const { replySnippets, setReplySnippets, composerInputAvailable } = editor;
  const [activeId, setActiveId] = useState<string>();
  const popup = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (typeof Highlight === "undefined") return;
    const ranges = replySnippets.flatMap(({ range }) => range ? [range] : []);
    if (!ranges.length) return;
    CSS.highlights.set("pending-replies", new Highlight(...ranges));
    let timer: number | undefined;
    function hover(event: MouseEvent) {
      if (popup.current?.contains(event.target as Node) || popup.current?.contains(document.activeElement)) {
        window.clearTimeout(timer);
        timer = undefined;
        return;
      }
      const hit = !event.buttons && underPointer(event, replySnippets);
      if (hit) {
        window.clearTimeout(timer);
        timer = undefined;
        setActiveId(hit.id);
      } else if (popup.current && timer === undefined) {
        // Give the pointer time to cross the gap between the quote and editor.
        timer = window.setTimeout(() => {
          timer = undefined;
          if (!popup.current?.contains(document.activeElement)) setActiveId(undefined);
        }, 250);
      }
    }
    if (composerInputAvailable) document.addEventListener("mousemove", hover);
    return () => {
      document.removeEventListener("mousemove", hover);
      window.clearTimeout(timer);
      CSS.highlights.delete("pending-replies");
    };
  }, [replySnippets, composerInputAvailable]);

  const active = replySnippets.find(({ id }) => id === activeId);
  if (!active?.range || !composerInputAvailable) return null;
  return (
    <Popover open onOpenChange={() => setActiveId(undefined)}>
      <PopoverAnchor virtualRef={{ current: active.range }} />
      <PopoverContent
        key={active.id}
        ref={popup}
        side="top"
        sideOffset={8}
        collisionPadding={8}
        hideWhenDetached
        onOpenAutoFocus={(event) => event.preventDefault()}
        onCloseAutoFocus={(event) => event.preventDefault()}
        // Radix can unmount on pointerdown before the browser blurs the field.
        onPointerDownOutside={() => popup.current?.querySelector("textarea")?.blur()}
        onEscapeKeyDown={(event) => {
          if (event.target instanceof HTMLTextAreaElement && popup.current?.contains(event.target)) event.preventDefault();
        }}
        aria-label={active.quote}
        className="w-80 max-w-(--radix-popover-content-available-width)"
      >
        <div className="-my-1.5 -mr-0.5 -ml-1.5 flex items-center">
          <ReplyCommentEditor
            comment={active.comment}
            onEdit={(comment) => setReplySnippets((items) => items.map(item => item.id === active.id ? { ...item, comment } : item))}
            onFinish={() => setActiveId(undefined)}
          />
          <Button type="button" variant="ghost" size="icon-xs" hoverTone="danger" aria-label={msg("common.delete")} onClick={() => {
            setReplySnippets((items) => items.filter(({ id }) => id !== active.id));
            setActiveId(undefined);
          }}>
            <Trash2Icon />
          </Button>
        </div>
      </PopoverContent>
    </Popover>
  );
}
