import { locale } from "@/i18n/format";
import { msg } from "@/i18n";
import type { UsagePayload } from "../../types";
import { compactValue } from "./interactionNumbers";

export type ContextUsageProps = {
  compactThreshold: number | null;
  usage: UsagePayload | null;
};

export function tokens(count: number) {
  return compactValue(count).replace(/K$/, "k");
}

export function contextUsage(usage: UsagePayload | null, compactThreshold: number | null) {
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
