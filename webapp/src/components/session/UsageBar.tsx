import { useTranslation } from "react-i18next";
import { locale } from "@/i18n/format";
import { msg } from "@/i18n";
import { forwardRef, type ButtonHTMLAttributes } from "react";
import type { UsagePayload } from "../../types";
import { Progress } from "../ui/progress";
import { StatusLineItem } from "../ui/status-line";
import { contextLevel } from "./contextLevel";
import { compactValue } from "./interactionNumbers";

function tokens(count: number) {
  return compactValue(count).replace(/K$/, "k");
}

const tokenRows = () => [
  [msg("session.input"), "input_tokens"],
  [msg("common.output"), "output_tokens"],
  [msg("session.reasoning"), "reasoning_tokens"],
] as const;

function contextUsage(usage: UsagePayload | null, compactThreshold: number | null) {
  const used = usage?.context_tokens ?? 0;
  const limit = compactThreshold ?? 0;
  const percent = used > 0 && limit > 0 ? Math.round((used / limit) * 100) : null;
  const label = percent === null ? msg("session.context") : msg("session.contextPercent", { value0: percent });
  const counts = `${used > 0 ? used.toLocaleString(locale()) : "--"} / ${limit > 0 ? limit.toLocaleString(locale()) : "--"}`;
  const detail = used <= 0
    ? msg("session.noResponseUsageYet")
    : limit <= 0
      ? msg("session.compactionThresholdUnavailable")
      : msg("session.tokensBeforeCompaction");
  return { used, limit, percent, label, counts, detail };
}

type UsageBarOwnProps = {
  compactThreshold: number | null;
  usage: UsagePayload | null;
  /** Clicking opens run history in the parent dropdown. */
  interactive?: boolean;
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
    ...buttonProps
  },
  forwardedRef,
) {
  const { t: msg } = useTranslation("ui");
  const { percent, label, counts, detail } = contextUsage(usage, compactThreshold);

  return (
    <StatusLineItem
      ref={forwardedRef}
      aria-label={`${interactive ? `${msg("session.runHistory")} ` : ""}${label}. ${counts}. ${detail}`}
      {...buttonProps}
    >
      <svg
        aria-hidden="true"
        data-slot="context-ring"
        data-tone={percent === null ? "default" : contextLevel(percent)}
        viewBox="0 0 20 20"
        fill="none"
        stroke="currentColor"
        strokeWidth="3"
        className="size-4 -rotate-90 data-[tone=warning]:text-(--color-warning) data-[tone=danger]:text-destructive"
      >
        <circle cx="10" cy="10" r="8" className="text-muted-foreground/40" />
        <circle cx="10" cy="10" r="8" pathLength="100" strokeDasharray={`${Math.min(percent ?? 0, 100)} 100`} />
      </svg>
    </StatusLineItem>
  );
});

export function ContextUsage({ compactThreshold, usage }: Pick<UsageBarOwnProps, "compactThreshold" | "usage">) {
  const { t: msg } = useTranslation("ui");
  const { used, limit, percent, counts, detail } = contextUsage(usage, compactThreshold);

  return (
    <div className="flex flex-col gap-3 px-3 py-2 tabular-nums">
      <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
        <span className="font-medium">{msg("session.context")}</span>
        <span className="text-muted-foreground" title={msg("session.remainingTokens", { value0: counts })}>
          {used > 0 ? tokens(used) : "--"} / {limit > 0 ? tokens(limit) : "--"}
        </span>
      </div>
      {percent !== null ? (
        <Progress size="lg" value={Math.min(percent, 100)} aria-label={msg("session.contextUsed")} />
      ) : (
        <span className="text-xs text-muted-foreground">{detail}</span>
      )}
      {usage && used > 0 && (
        <dl className="flex flex-col gap-1 text-sm">
          {tokenRows().map(([name, key]) => (
            <div key={key} className="flex justify-between gap-3">
              <dt className="text-muted-foreground">{name}</dt>
              <dd className="flex items-baseline gap-2">
                {key === "input_tokens" ? <CachedShare usage={usage} /> : null}
                <span title={usage[key].toLocaleString(locale())}>{tokens(usage[key])}</span>
              </dd>
            </div>
          ))}
        </dl>
      )}
    </div>
  );
}

/** Input tokens already include cached reads, so this is a share, not an extra amount. */
function CachedShare({ usage }: { usage: UsagePayload }) {
  const { t: msg } = useTranslation("ui");
  const { cached_input_tokens: cached, input_tokens: input } = usage;
  const percent = input > 0 ? Math.min(100, Math.floor((cached / input) * 100)) : 0;
  if (percent <= 0) return null;
  return (
    <span
      className="text-xs text-muted-foreground"
      title={msg("session.ofInputTokensCached", { value0: cached.toLocaleString(locale()), value1: input.toLocaleString(locale()) })}
    >
      {percent}{msg("session.cachedPercentSuffix")}
    </span>
  );
}
