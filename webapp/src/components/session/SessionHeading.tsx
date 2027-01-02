import { useTranslation } from "react-i18next";
import type { ReactNode, Ref } from "react";
import { ArrowLeftIcon, CalendarClockIcon } from "lucide-react";
import { Link } from "react-router-dom";
import { TruncatedText } from "../TruncatedText";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";
import type { useSessionDisplay } from "./useSessionDisplay";
import type { SessionRoute } from "./useSessionRoute";

/** Shared by everything stacked around the transcript, so their edges line up with it. */
export const SESSION_GUTTER_CLASS = "mx-(--transcript-scrollbar) px-3 @3xl/chat:px-6";
export const SESSION_COLUMN_CLASS = "mx-auto w-full max-w-4xl";

/**
 * The page title. It floats over the transcript without a bar of its own, and
 * leaves room for the prompt being read (see `CurrentPrompt`).
 */
export function SessionHeading({
  route: { isSubAgentRoute, loadedSessionRecord, routeSubAgentId }, display, promptRef,
}: {
  route: SessionRoute;
  display: ReturnType<typeof useSessionDisplay>;
  promptRef: Ref<HTMLSpanElement>;
}) {
  const { t: msg } = useTranslation("ui");
  // Nothing is shown until the session record has loaded, so "Untitled
  // session" does not flash first. The transition key is only set once a real
  // title exists: a later title change (the generated title replacing the
  // first-message placeholder) fades in, the first title does not.
  if (!loadedSessionRecord) return null;
  // Agent titles continue with their task, which is also the first prompt below.
  const subAgentTitle = isSubAgentRoute ? display.selectedSubAgent?.title.split("·", 1)[0].trim() : null;
  const title = [loadedSessionRecord.title || msg("session.untitledSession"), subAgentTitle].filter(Boolean).join(" › ");
  const transitionKey = loadedSessionRecord.title
    ? [loadedSessionRecord.session_id, routeSubAgentId].filter(Boolean).join("/")
    : undefined;
  return (
    <header data-session-heading="" className={`flex h-12 shrink-0 items-center ${SESSION_GUTTER_CLASS}`}>
      <div className={`flex min-w-0 items-center gap-2 pr-20 pl-10 text-sm ${SESSION_COLUMN_CLASS}`}>
        {isSubAgentRoute ? (
          <HeadingLink to={`/sessions/${encodeURIComponent(loadedSessionRecord.session_id)}`} label={msg("session.backToMainSession")}>
            <ArrowLeftIcon aria-hidden="true" className="size-4" />
          </HeadingLink>
        ) : null}
        {loadedSessionRecord.schedule_id ? (
          <HeadingLink
            to={`/schedules/${encodeURIComponent(loadedSessionRecord.schedule_id)}`}
            label={msg("session.openScheduledTask")}
            hint={msg("session.startedByAScheduledTaskOpenIt")}
          >
            <CalendarClockIcon aria-hidden="true" className="size-4" />
          </HeadingLink>
        ) : null}
        <h1 className="flex min-w-0 font-medium has-[+:not(:empty)]:max-w-3/5 has-[+:not(:empty)]:shrink-0">
          <TruncatedText data-session-title="" transitionKey={transitionKey}>{title}</TruncatedText>
        </h1>
        <span ref={promptRef} className="flex min-w-0 flex-1" />
      </div>
    </header>
  );
}

function HeadingLink({ to, label, hint = label, children }: {
  to: string; label: string; hint?: string; children: ReactNode;
}) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Link
          to={to}
          aria-label={label}
          className="shrink-0 rounded-sm text-muted-foreground outline-none hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50"
        >
          {children}
        </Link>
      </TooltipTrigger>
      <TooltipContent side="bottom">{hint}</TooltipContent>
    </Tooltip>
  );
}
