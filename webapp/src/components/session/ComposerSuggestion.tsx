import { useTranslation } from "react-i18next";
import { Button } from "../ui/button";

export function ComposerSuggestion({ text, onEdit }: { text: string; onEdit: () => void }) {
  const { t: msg } = useTranslation("ui");
  return (
    <div className="pointer-events-none relative z-20 col-start-1 row-start-1 min-w-0 px-2.5 py-2 text-base whitespace-pre-wrap wrap-anywhere text-muted-foreground md:text-sm">
      <span aria-hidden="true">{text}</span>{" "}
      <Button
        type="button"
        variant="outline"
        size="xs"
        className="pointer-events-auto h-5 ml-1 align-top"
        aria-label={msg("session.editSuggestedMessage", { value0: text })}
        aria-keyshortcuts="Tab"
        onClick={onEdit}
      >
        Tab
      </Button>
    </div>
  );
}
