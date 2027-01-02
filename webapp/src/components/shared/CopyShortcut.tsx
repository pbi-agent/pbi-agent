import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import { useEffect, useState } from "react";
import { CheckIcon, CopyIcon } from "lucide-react";

import { Button } from "../ui/button";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "../ui/tooltip";

type CopyStatus = "idle" | "copied" | "failed";
const COPY_FEEDBACK_DURATION_MS = 3000;

/** Call it right in the click, also for text that still has to load. */
export async function writeClipboardText(text: string | Promise<string>): Promise<void> {
  if (typeof navigator === "undefined" || !navigator.clipboard?.writeText) {
    throw new Error(msg("other.clipboardIsUnavailable"));
  }
  if (typeof text !== "string" && typeof ClipboardItem !== "undefined") {
    // Safari only allows a write that starts during the click, so the text follows later.
    const blob = text.then((loaded) => new Blob([loaded], { type: "text/plain" }));
    await navigator.clipboard.write([new ClipboardItem({ "text/plain": blob })]);
    return;
  }
  await navigator.clipboard.writeText(await text);
}

export function CopyShortcut({
  text,
  ariaLabel = msg("other.copy"),
  className,
  size = "icon-sm",
  variant = "outline",
}: {
  text: string;
  variant?: "outline" | "ghost";
  size?: "icon-xs" | "icon-sm";
  ariaLabel?: string;
  className?: string;
}) {
  const { t: msg } = useTranslation("ui");
  const [status, setStatus] = useState<CopyStatus>("idle");

  useEffect(() => {
    if (status === "idle") {
      return undefined;
    }

    const timeout = window.setTimeout(() => setStatus("idle"), COPY_FEEDBACK_DURATION_MS);
    return () => window.clearTimeout(timeout);
  }, [status]);

  const tooltipLabel =
    status === "copied" ? msg("other.copied")
    : status === "failed" ? msg("common.copyFailed")
    : msg("other.copy");
  const buttonLabel = status === "idle" ? ariaLabel : tooltipLabel;
  const Icon = status === "copied" ? CheckIcon : CopyIcon;

  async function copyText(): Promise<void> {
    try {
      await writeClipboardText(text);
      setStatus("copied");
    } catch {
      setStatus("failed");
    }
  }

  return (
    <TooltipProvider>
      <Tooltip>
        <TooltipTrigger asChild>
          <Button
            type="button"
            variant={variant}
            size={size}
            className={className}
            aria-label={buttonLabel}
            data-copy-status={status}
            onClick={(event) => {
              event.stopPropagation();
              // Restoring pointer focus on tab return reopens the tooltip.
              // Keyboard and assistive clicks have zero detail and keep focus.
              if (event.detail > 0) event.currentTarget.blur();
              void copyText();
            }}
          >
            <Icon aria-hidden="true" />
          </Button>
        </TooltipTrigger>
        <TooltipContent>{tooltipLabel}</TooltipContent>
      </Tooltip>
    </TooltipProvider>
  );
}
