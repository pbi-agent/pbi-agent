import { forwardRef, type ButtonHTMLAttributes } from "react";
import type { UsagePayload } from "../../types";
import { CellMeter } from "../ui/cell-meter";
import { Progress } from "../ui/progress";
import { StatusLineItem } from "../ui/status-line";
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

function contextUsage(usage: UsagePayload | null, compactThreshold: number | null) {
  const used = usage?.context_tokens ?? 0;
  const limit = compactThreshold ?? 0;
  const percent = used > 0 && limit > 0 ? Math.round((used / limit) * 100) : null;
  const label = percent === null ? "Context" : `${percent}% context`;
  const counts = `${used > 0 ? used.toLocaleString() : "--"} / ${limit > 0 ? limit.toLocaleString() : "--"}`;
  const detail = used <= 0
    ? "No response usage yet"
    : limit <= 0
      ? "Compaction threshold unavailable"
      : "Tokens before compaction";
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
  const { percent, label, counts, detail } = contextUsage(usage, compactThreshold);

  return (
    <StatusLineItem
      ref={forwardedRef}
      aria-label={`${interactive ? "Run history. " : ""}${label}. ${counts}. ${detail}`}
      {...buttonProps}
    >
      {/* Either one is enough when space is short: the number, or the empty meter. */}
      <span data-drop={percent === null ? undefined : "6"} className="inline-flex">
        <CellMeter percent={percent} tone={percent === null ? "default" : contextLevel(percent)} />
      </span>
      <span data-drop={percent === null ? "4" : undefined} className="tabular-nums">{percent === null ? "Context" : `${percent}%`}</span>
    </StatusLineItem>
  );
});

export function ContextUsage({ compactThreshold, usage }: Pick<UsageBarOwnProps, "compactThreshold" | "usage">) {
  const { used, limit, percent, counts, detail } = contextUsage(usage, compactThreshold);

  return (
    <div className="flex flex-col gap-3 px-3 py-2 tabular-nums">
      <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
        <span className="font-medium">Context</span>
        <span className="text-muted-foreground" title={`${counts} tokens before compaction`}>
          {used > 0 ? tokens(used) : "--"} / {limit > 0 ? tokens(limit) : "--"}
        </span>
      </div>
      {percent !== null ? (
        <Progress size="lg" value={Math.min(percent, 100)} aria-label="Context used" />
      ) : (
        <span className="text-xs text-muted-foreground">{detail}</span>
      )}
      {usage && used > 0 && (
        <dl className="flex flex-col gap-1 text-sm">
          {tokenRows.map(([name, key]) => (
            <div key={key} className="flex justify-between gap-3">
              <dt className="text-muted-foreground">{name}</dt>
              <dd className="flex items-baseline gap-2">
                {key === "input_tokens" ? <CachedShare usage={usage} /> : null}
                <span title={usage[key].toLocaleString()}>{tokens(usage[key])}</span>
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
  const { cached_input_tokens: cached, input_tokens: input } = usage;
  const percent = input > 0 ? Math.min(100, Math.floor((cached / input) * 100)) : 0;
  if (percent <= 0) return null;
  return (
    <span
      className="text-xs text-muted-foreground"
      title={`${cached.toLocaleString()} of ${input.toLocaleString()} input tokens cached`}
    >
      {percent}% cached
    </span>
  );
}
