import { cn } from "@/lib/utils";
import { useMessageScroller, useMessageScrollerScrollable } from "@shadcn/react/message-scroller";
import { AlignRightIcon } from "lucide-react";
import { useContext, useState } from "react";
import { Button } from "../ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "../ui/dropdown-menu";
import { ActivityFollow } from "./activityFollow";
import { type DisplayRenderUnit } from "./timelineUnits";

export function MessageJumpMenu({ units }: { units: DisplayRenderUnit[] }) {
  const follow = useContext(ActivityFollow);
  const { scrollToMessage, scrollToEnd } = useMessageScroller();
  const [open, setOpen] = useState(false);
  if (!units.some((unit) => unit.kind === "message")) return null;
  return (
    <DropdownMenu open={open} onOpenChange={setOpen}>
      <div
        className={cn(
          "absolute end-5 top-3 z-10 transition-opacity duration-150 motion-reduce:transition-none",
          !open && "opacity-70 pointer-fine:opacity-0 pointer-fine:group-hover/transcript:opacity-60 hover:opacity-100! has-focus-visible:opacity-100!",
        )}
      >
        <DropdownMenuTrigger asChild>
          <Button type="button" variant="ghost" size="icon-sm" aria-label="Jump to message" title="Jump to message">
            <AlignRightIcon aria-hidden="true" />
          </Button>
        </DropdownMenuTrigger>
      </div>
      <DropdownMenuContent
        align="end"
        aria-label="Jump to message"
        className="w-80 max-w-(--radix-dropdown-menu-content-available-width)"
      >
        <DropdownMenuItem onSelect={() => follow.paused ? follow.resume() : scrollToEnd()}>
          Jump to latest
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        {open && units.map((unit) => {
          if (unit.kind !== "message") return null;
          const { item } = unit;
          const sender = item.role === "user" ? "You" : item.role === "assistant" ? "Assistant" : item.role;
          const preview = item.content.trim().slice(0, 120) || item.imageAttachments?.[0]?.name || "Attachment";
          return (
            <DropdownMenuItem
              key={item.itemId}
              aria-label={`${sender}: ${preview}`}
              textValue={preview}
              onSelect={() => scrollToMessage(item.itemId, { align: "start" })}
            >
              <span className="shrink-0 capitalize text-muted-foreground">{sender}</span>
              <span className="truncate">{preview}</span>
            </DropdownMenuItem>
          );
        })}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export function NewMessagesButton({ changeKey, sent }: { changeKey: string; sent: boolean }) {
  const { end: awayFromLatest } = useMessageScrollerScrollable();
  const { scrollToEnd } = useMessageScroller();
  // Scrolling into history alone isn't an unread event. Remember what was
  // visible at the live edge, ignoring hidden retries and timer ticks.
  const [seen, setSeen] = useState(changeKey);
  if (!awayFromLatest || sent) {
    if (seen !== changeKey) setSeen(changeKey);
    return null;
  }
  if (seen === changeKey) return null;
  return (
    <Button
      type="button"
      variant="secondary"
      size="sm"
      className="absolute bottom-2 left-1/2 z-10 -translate-x-1/2"
      data-new-messages
      onClick={() => scrollToEnd({ behavior: "smooth" })}
    >
      New messages below
    </Button>
  );
}
