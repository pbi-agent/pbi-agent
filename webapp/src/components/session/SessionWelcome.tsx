import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import { cn } from "@/lib/utils";
import { useContext, useEffect, useState } from "react";
import { Button } from "../ui/button";
import { DotMatrix } from "../ui/dot-matrix";
import { Kbd } from "../ui/kbd";
import { HIGHLIGHT_COLORS } from "./promptHighlights";
import { SessionActionsContext } from "./sessionActions";
import { AT, BANG, CHECK, CHECK_START, DIFF, DIFF_START, DOLLAR, FOLDER, LOGO, OPEN_FOLDER, SLASH } from "./welcomeGlyphs";

type Picture = { art: string[]; start?: string[]; color?: string };

const DRAFTS = [
  {
    start: FOLDER,
    art: OPEN_FOLDER,
    get label() { return msg("session.exploreWorkspace"); },
    prompt: "Explain the structure of this workspace and its main entry points.",
  },
  {
    start: DIFF_START,
    art: DIFF,
    get label() { return msg("session.reviewChanges"); },
    prompt: "Review the current changes for bugs and missing tests.",
  },
  {
    start: CHECK_START,
    art: CHECK,
    get label() { return msg("session.runTests"); },
    prompt: "Run the relevant tests and summarize any failures.",
  },
];

// Same colors as the tokens these keys start in the composer.
const KEYS = [
  { art: DOLLAR, color: HIGHLIGHT_COLORS.skill, kbd: "$", get label() { return msg("session.skill"); } },
  { art: SLASH, color: HIGHLIGHT_COLORS.command, kbd: "/", get label() { return msg("common.command"); } },
  { art: BANG, color: HIGHLIGHT_COLORS.shell, kbd: "!", get label() { return msg("common.shell"); } },
  { art: AT, color: HIGHLIGHT_COLORS.mention, kbd: "@", get label() { return msg("common.file"); } },
];

export function SessionWelcome() {
  const { t: msg } = useTranslation("ui");
  const actions = useContext(SessionActionsContext);
  const [hovered, setHovered] = useState<Picture | null>(null);
  const [focused, setFocused] = useState<Picture | null>(null);
  const { art, start, color }: Picture = hovered ?? focused ?? { art: LOGO };
  const [finished, setFinished] = useState(false);
  const animate = start && !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  useEffect(() => {
    if (!animate) return;
    const timer = window.setTimeout(() => setFinished(true), 420);
    return () => {
      window.clearTimeout(timer);
      setFinished(false);
    };
  }, [animate, start]);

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
        <DotMatrix art={animate && !finished ? start : art} />
      </div>
      <div role="status" aria-live="polite" className="flex shrink-0 flex-col items-center text-center">
        <h1 className="font-mono text-lg font-medium">
          <span className="text-muted-foreground">{">_"}</span> {msg("shared.welcome")}
        </h1>
      </div>
      {actions && (
        <ul aria-label={msg("session.drafts")} className="max-w-full shrink-0">
          {DRAFTS.map((draft) => (
            <li key={draft.prompt}>
              <Button
                type="button"
                variant="ghost"
                className="h-auto w-full"
                onClick={() => actions.suggest(draft.prompt)}
                {...showOnDisplay(draft)}
              >
                <span className="flex w-full min-w-0 flex-col items-start py-2 @xl/chat:flex-row @xl/chat:gap-4">
                  <span className="shrink-0 text-left whitespace-normal @xl/chat:w-52">{draft.label}</span>
                  <span lang="en" className="min-w-0 max-w-full truncate font-normal text-muted-foreground">{draft.prompt}</span>
                </span>
              </Button>
            </li>
          ))}
        </ul>
      )}
      <ul aria-label={msg("session.composerKeys")} className="mt-auto grid w-full shrink-0 grid-cols-2 @md/chat:flex @md/chat:justify-center">
        {KEYS.map((key) => {
          const hint = (
            <>
              <Kbd variant="outline">{key.kbd}</Kbd>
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
