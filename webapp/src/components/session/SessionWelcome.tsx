import { cn } from "@/lib/utils";
import { useContext, useState } from "react";
import { Button } from "../ui/button";
import { DotMatrix } from "../ui/dot-matrix";
import { Kbd } from "../ui/kbd";
import { HIGHLIGHT_COLORS } from "./promptHighlights";
import { SessionActionsContext } from "./sessionActions";
import { AT, BANG, CHECK, DIFF, DOLLAR, LOGO, MAGNIFIER, SLASH } from "./welcomeGlyphs";

type Picture = { art: string[]; color?: string };

const DRAFTS = [
  {
    art: MAGNIFIER,
    label: "Explore workspace",
    prompt: "Explain the structure of this workspace and its main entry points.",
  },
  {
    art: DIFF,
    label: "Review changes",
    prompt: "Review the current changes for bugs and missing tests.",
  },
  {
    art: CHECK,
    label: "Run tests",
    prompt: "Run the relevant tests and summarize any failures.",
  },
];

// Same colors as the tokens these keys start in the composer.
const KEYS = [
  { art: DOLLAR, color: HIGHLIGHT_COLORS.skill, kbd: "$", label: "Skill" },
  { art: SLASH, color: HIGHLIGHT_COLORS.command, kbd: "/", label: "Command" },
  { art: BANG, color: HIGHLIGHT_COLORS.shell, kbd: "!", label: "Shell" },
  { art: AT, color: HIGHLIGHT_COLORS.mention, kbd: "@", label: "File" },
];

export function SessionWelcome() {
  const actions = useContext(SessionActionsContext);
  const [hovered, setHovered] = useState<Picture | null>(null);
  const [focused, setFocused] = useState<Picture | null>(null);
  const { art, color }: Picture = hovered ?? focused ?? { art: LOGO };
  const showOnDisplay = (picture: Picture) => ({
    onPointerEnter: () => setHovered(picture),
    onPointerLeave: () => setHovered(null),
    onFocus: () => setFocused(picture),
    onBlur: () => setFocused(null),
  });

  return (
    <div className="flex min-h-0 flex-1 flex-col items-center gap-4">
      {/* Only the display gives way when the window is short. */}
      <div
        className={cn(
          "mt-auto flex min-h-0 w-full justify-center text-primary transition-colors motion-reduce:transition-none",
          color,
        )}
      >
        <DotMatrix art={art} />
      </div>
      <div role="status" aria-live="polite" className="flex shrink-0 flex-col items-center gap-2 text-center">
        <h1 className="font-mono text-lg font-medium">
          <span className="text-muted-foreground">{">_"}</span> work smart
        </h1>
        <p className="text-sm text-muted-foreground">Type a prompt below, or start from a draft.</p>
      </div>
      {actions && (
        <ul aria-label="Drafts" className="max-w-full shrink-0">
          {DRAFTS.map((draft) => (
            <li key={draft.label}>
              <Button
                type="button"
                variant="ghost"
                className="h-auto w-full"
                onClick={() => actions.suggest(draft.prompt)}
                {...showOnDisplay(draft)}
              >
                <span className="flex w-full min-w-0 flex-col items-start py-2 @xl/chat:flex-row @xl/chat:gap-4">
                  <span className="w-36 shrink-0 text-left">{draft.label}</span>
                  <span className="max-w-full truncate font-normal text-muted-foreground">{draft.prompt}</span>
                </span>
              </Button>
            </li>
          ))}
        </ul>
      )}
      <ul aria-label="Composer keys" className="mt-auto grid w-full shrink-0 grid-cols-2 @md/chat:flex @md/chat:justify-center">
        {KEYS.map((key) => {
          const hint = (
            <>
              <span className={cn("inline-flex rounded-sm border-b-2 border-current", key.color)}>
                <Kbd><span className="text-foreground">{key.kbd}</span></Kbd>
              </span>
              {key.label}
            </>
          );
          return (
            <li key={key.kbd} className="text-muted-foreground">
              {actions ? (
                <Button
                  type="button"
                  variant="ghost"
                  className="w-full justify-start"
                  onClick={() => actions.suggest(key.kbd)}
                  {...showOnDisplay(key)}
                >
                  {hint}
                </Button>
              ) : <span className="flex items-center gap-2 px-4 text-sm">{hint}</span>}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
