import { useTranslation } from "react-i18next";
import { useState, type ReactNode } from "react";
import { CircleHelpIcon } from "lucide-react";
import { Button } from "../ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";

/** Help button shown beside a field label. Opens on hover, focus and tap. */
export function FieldHint({ label, accessibleName, children }: { label: string; accessibleName?: string; children: ReactNode }) {
  const { t: msg } = useTranslation("ui");
  const [open, setOpen] = useState(false);
  return (
    <Tooltip open={open} onOpenChange={setOpen}>
      <TooltipTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="icon-xs"
          aria-label={accessibleName ?? msg("other.about", { value0: label })}
          onClick={(event) => {
            // Radix closes on click, which would leave touch users without the text.
            event.preventDefault();
            setOpen(true);
          }}
        >
          <CircleHelpIcon aria-hidden="true" />
        </Button>
      </TooltipTrigger>
      <TooltipContent>{children}</TooltipContent>
    </Tooltip>
  );
}
