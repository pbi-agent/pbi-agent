import { forwardRef, type ButtonHTMLAttributes } from "react";
import type { UsagePayload } from "../../types";
import { Button } from "../ui/button";
import { HoverCard, HoverCardContent, HoverCardTrigger } from "../ui/hover-card";
import { Progress } from "../ui/progress";
import { contextLevel } from "./contextLevel";
import { compactValue } from "./interactionNumbers";

function tokens(count: number) {
  return compactValue(count).replace(/K$/, "k");
}

const tokenRows = [
  ["Input", "input_tokens"],
  ["Output", "output_tokens"],
  ["Reasoning", "reasoning_tokens"],
] as const;

type UsageBarOwnProps = {
  compactThreshold: number | null;
  usage: UsagePayload | null;
  /** Clicking opens run history in the parent dropdown. */
  interactive?: boolean;
  /** Suppresses the hover card, e.g. while an attached dropdown is open. */
  tooltipSuppressed?: boolean;
};

type UsageBarProps = UsageBarOwnProps &
  Omit<
    ButtonHTMLAttributes<HTMLButtonElement>,
    keyof UsageBarOwnProps | "type" | "role"
  >;

export const UsageBar = forwardRef<HTMLButtonElement, UsageBarProps>(function UsageBar(
  {
    compactThreshold,
    usage,
    interactive = false,
    tooltipSuppressed = false,
    ...buttonProps
  },
  forwardedRef,
) {
  const used = usage?.context_tokens ?? 0;
  const limit = compactThreshold ?? 0;
  const percent = used > 0 && limit > 0 ? Math.round((used / limit) * 100) : null;
  const label = percent === null ? "Context" : `${percent}% context`;
  const counts = `${used > 0 ? used.toLocaleString() : "—"} / ${limit > 0 ? limit.toLocaleString() : "—"}`;
  const detail = used <= 0
    ? "No response usage yet"
    : limit <= 0
      ? "Compaction threshold unavailable"
      : "Tokens before compaction";

  return (
    <HoverCard openDelay={10} closeDelay={100}>
      <HoverCardTrigger asChild>
        <Button
          ref={forwardedRef}
          type="button"
          variant="outline"
          size="pill"
          tone={percent === null ? "default" : contextLevel(percent)}
          aria-label={`${interactive ? "Run history. " : ""}${label}. ${counts}. ${detail}`}
          {...buttonProps}
        >
          {label}
        </Button>
      </HoverCardTrigger>
      {!tooltipSuppressed && (
        <HoverCardContent
          variant="context"
          collisionPadding={12}
          className="max-w-(--radix-hover-card-content-available-width)"
        >
          <div className="flex flex-col gap-3 tabular-nums">
            <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
              <span className="font-medium">Context</span>
              <span className="text-muted-foreground" title={`${counts} tokens before compaction`}>
                {used > 0 ? tokens(used) : "—"} / {limit > 0 ? tokens(limit) : "—"}
              </span>
            </div>
            {percent !== null ? (
              <Progress size="lg" value={Math.min(percent, 100)} aria-label="Context used" />
            ) : (
              <span className="text-xs text-muted-foreground">{detail}</span>
            )}
            {usage && used > 0 && (
              <dl className="flex flex-col gap-1">
                {tokenRows.map(([name, key]) => (
                  <div key={key} className="flex justify-between gap-3">
                    <dt className="text-muted-foreground">{name}</dt>
                    <dd title={usage[key].toLocaleString()}>{tokens(usage[key])}</dd>
                  </div>
                ))}
              </dl>
            )}
          </div>
        </HoverCardContent>
      )}
    </HoverCard>
  );
});
