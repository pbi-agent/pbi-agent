import { useQuery } from "@tanstack/react-query";
import type { CSSProperties } from "react";
import { useTranslation } from "react-i18next";
import { locale } from "@/i18n/format";
import { msg } from "@/i18n";
import { cn } from "@/lib/utils";
import { fetchSessionContext } from "../../api";
import type { SessionContextPart } from "../../types";
import { contextUsage, tokens, type ContextUsageProps } from "./contextUsage";

const PARTS = {
  messages: { label: () => msg("session.contextMessages"), color: "bg-(--series-1)" },
  tools: { label: () => msg("session.contextTools"), color: "bg-(--series-2)" },
  mcp_tools: { label: () => msg("session.contextMcpTools"), color: "bg-(--series-3)" },
  system_prompt: { label: () => msg("session.contextSystemPrompt"), color: "bg-(--series-4)" },
  project_rules: { label: () => msg("session.contextProjectRules"), color: "bg-(--series-5)" },
  skills: { label: () => msg("session.contextSkills"), color: "bg-(--series-6)" },
} as const;

type Part = Omit<SessionContextPart, "kind"> & { kind: keyof typeof PARTS };

/** The provider reports only a total: what the fixed parts do not explain is messages. */
function withMessages(fixed: SessionContextPart[], used: number): Part[] {
  const messages = used - fixed.reduce((sum, part) => sum + part.tokens, 0);
  // Right after a compaction the total covers the summary alone.
  if (!fixed.length || messages <= 0) return [];
  return [{ kind: "messages", tokens: messages, count: null }, ...fixed];
}

function share(count: number, limit: number) {
  return (count / limit).toLocaleString(locale(), {
    style: "percent", minimumFractionDigits: 1, maximumFractionDigits: 1,
  });
}

function Row({ color, name, count, value, limit }: {
  color: string; name: string; count?: number | null; value: number; limit: number;
}) {
  return (
    <div className="flex items-center gap-2">
      <dt className="flex min-w-0 flex-1 items-center gap-2 text-muted-foreground">
        <span aria-hidden="true" className={cn("size-2 shrink-0 rounded-xs", color)} />
        <span className="truncate">{name}{count ? ` (${count})` : ""}</span>
      </dt>
      <dd className="flex text-right">
        <span className="text-muted-foreground">{tokens(value)}</span>
        <span className="w-13">{share(value, limit)}</span>
      </dd>
    </div>
  );
}

/** What fills the context, for the tooltip of the context button. */
export function ContextTooltip({ sessionId, compactThreshold, usage }: ContextUsageProps & {
  sessionId: string | null;
}) {
  const { t: msg } = useTranslation("ui");
  const { used, limit, percent, label, detail } = contextUsage(usage, compactThreshold);
  const { data } = useQuery({
    queryKey: ["session-context", sessionId],
    queryFn: () => fetchSessionContext(sessionId ?? ""),
    enabled: sessionId !== null && percent !== null,
    staleTime: 0,
  });

  if (percent === null) {
    return (
      <span className="flex flex-col">
        <span>{label}</span>
        <span className="font-normal text-muted-foreground">{detail}</span>
      </span>
    );
  }

  const parts = withMessages(data ?? [], used);
  const segments = parts.length
    ? parts.map((part) => ({ key: part.kind, color: PARTS[part.kind].color, value: part.tokens }))
    : [{ key: "used", color: "bg-primary", value: used }];
  const free = Math.max(limit - used, 0);
  return (
    <div className="flex w-64 max-w-full flex-col gap-2 py-1 text-left tabular-nums">
      <div className="flex justify-between gap-3">
        <span>{label}</span>
        <span className="font-normal text-muted-foreground">{tokens(used)} / {tokens(limit)}</span>
      </div>
      <div aria-hidden="true" data-slot="context-parts" className="flex h-1.5 overflow-hidden rounded-full bg-muted">
        {segments.map(({ key, color, value }) => (
          <span key={key} className={cn("w-(--share)", color)} style={{ "--share": `${(value / Math.max(limit, used)) * 100}%` } as CSSProperties} />
        ))}
      </div>
      <dl className="flex flex-col gap-1 font-normal">
        {parts.map((part) => (
          <Row key={part.kind} color={PARTS[part.kind].color} name={PARTS[part.kind].label()} count={part.count} value={part.tokens} limit={limit} />
        ))}
        <Row color="bg-muted-foreground/30" name={msg("session.contextFree")} value={free} limit={limit} />
      </dl>
      {parts.length ? <span className="font-normal text-muted-foreground">{msg("session.contextEstimated")}</span> : null}
    </div>
  );
}
