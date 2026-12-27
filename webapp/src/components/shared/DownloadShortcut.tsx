import { useTranslation } from "react-i18next";
import { DownloadIcon } from "lucide-react";
import { downloadBlob } from "@/lib/download";
import { Button } from "../ui/button";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "../ui/tooltip";

/** Saves a file built on click. Matches `CopyShortcut`. */
export function DownloadShortcut({ file, ariaLabel, size = "icon-sm" }: {
  file: () => { name: string; content: string; type: string };
  ariaLabel: string;
  size?: "icon-xs" | "icon-sm";
}) {
  const { t: msg } = useTranslation("ui");
  return (
    <TooltipProvider>
      <Tooltip>
        <TooltipTrigger asChild>
          <Button
            type="button"
            variant="outline"
            size={size}
            aria-label={ariaLabel}
            onClick={(event) => {
              event.stopPropagation();
              const { name, content, type } = file();
              downloadBlob(name, content, type);
            }}
          >
            <DownloadIcon aria-hidden="true" />
          </Button>
        </TooltipTrigger>
        <TooltipContent>{msg("common.download")}</TooltipContent>
      </Tooltip>
    </TooltipProvider>
  );
}
