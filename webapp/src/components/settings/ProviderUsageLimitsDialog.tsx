import { useTranslation } from "react-i18next";
import { locale } from "@/i18n/format";
import { msg } from "@/i18n";
import type { ComponentProps } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  ActivityIcon,
  AlertTriangleIcon,
  CalendarClockIcon,
  CoinsIcon,
  GaugeIcon,
  InfinityIcon,
  RefreshCcwIcon,
  ShieldCheckIcon,
} from "lucide-react";
import { fetchProviderUsageLimits } from "../../api";
import type {
  ProviderUsageLimitsResponse,
  ProviderView,
  UsageLimitBucket,
  UsageLimitWindow,
} from "../../types";
import { Badge } from "../ui/badge";
import { Progress } from "../ui/progress";
import { Button } from "../ui/button";
import { FormDialog } from "../ui/form-dialog";
import { Skeleton } from "../ui/skeleton";
import { cn } from "@/lib/utils";

interface Props {
  provider: ProviderView;
  onClose: () => void;
}

type StatusKey = UsageLimitBucket["status"];

const STATUS_LABEL: Record<StatusKey, string> = {
  get ok() { return msg("settings.healthy"); },
  get warning() { return msg("settings.warning"); },
  get exhausted() { return msg("settings.exhausted"); },
  get unknown() { return msg("settings.unknown"); },
};

const STATUS_BADGE_VARIANTS: Record<StatusKey, ComponentProps<typeof Badge>["variant"]> = {
  ok: "success",
  warning: "warning",
  exhausted: "failed",
  unknown: "secondary",
};

function getProgressTone(percent: number | null): {
  bar: string;
  track: string;
  text: string;
} {
  if (percent == null) {
    return {
      bar: "bg-muted-foreground/40",
      track: "bg-muted",
      text: "text-muted-foreground",
    };
  }
  if (percent >= 90) {
    return {
      bar: "bg-destructive",
      track: "bg-destructive/10",
      text: "text-destructive",
    };
  }
  if (percent >= 70) {
    return {
      bar: "bg-chart-4",
      track: "bg-muted",
      text: "text-foreground",
    };
  }
  return {
    bar: "bg-primary",
    track: "bg-muted",
    text: "text-muted-foreground",
  };
}

function formatPercent(value: number | null): string | null {
  if (value == null) {
    return null;
  }
  return `${Math.round(value)}%`;
}

function formatUsageReset(window: UsageLimitWindow): string | null {
  if (window.reset_at_iso) {
    return new Date(window.reset_at_iso).toLocaleString(locale());
  }
  if (window.resets_at != null) {
    return new Date(window.resets_at * 1000).toLocaleString(locale());
  }
  return null;
}

function formatWindowLabel(window: UsageLimitWindow): string {
  if (window.name) {
    const lower = window.name.toLowerCase();
    if (lower === "primary" || lower === "secondary" || lower === "tertiary") {
      // Fall through to duration-based label.
    } else {
      return msg("settings.limit", { value0: window.name });
    }
  }
  const minutes = window.window_minutes;
  if (minutes == null) {
    return msg("settings.limitHeading");
  }
  const day = 24 * 60;
  const week = 7 * day;
  const month = 30 * day;
  const bias = 3;
  if (minutes <= day + bias) {
    return msg("settings.hLimit", { value0: Math.max(1, Math.floor((minutes + bias) / 60)) });
  }
  if (minutes <= week + bias) {
    return msg("settings.weeklyLimit");
  }
  if (minutes <= month + bias) {
    return msg("settings.monthlyLimit");
  }
  return msg("settings.annualLimit");
}

function formatFetchedAt(value: string | null | undefined): string | null {
  if (!value) {
    return null;
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return null;
  }
  return date.toLocaleString(locale());
}

function bucketTone(bucket: UsageLimitBucket): {
  bar: string;
  track: string;
  text: string;
} {
  if (bucket.unlimited) {
    return getProgressTone(0);
  }
  const peak = bucket.windows.reduce<number | null>((best, window) => {
    const used =
      window.used_percent ??
      (window.remaining_percent != null ? 100 - window.remaining_percent : null);
    if (used == null) {
      return best;
    }
    if (best == null || used > best) {
      return used;
    }
    return best;
  }, null);
  return getProgressTone(peak);
}

export function ProviderUsageLimitsDialog({ provider, onClose }: Props) {
  const { t: msg } = useTranslation("ui");
  const usageQuery = useQuery({
    queryKey: ["provider-usage-limits", provider.id],
    queryFn: () => fetchProviderUsageLimits(provider.id),
    staleTime: 30_000,
  });

  const accountLabel = usageQuery.data?.account_label ?? provider.auth_status.email ?? null;

  return (
    <FormDialog
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={msg("settings.usageLimits")}
      description={
        <span className="truncate">
          <span className="font-medium text-foreground">{provider.name}</span>
          {accountLabel ? <span className="ml-2">{accountLabel}</span> : null}
        </span>
      }
      icon={<GaugeIcon className="size-5" />}
      size="lg"
    >
      <div className="flex min-h-0 min-w-0 flex-col gap-4">
        <UsageDialogHeader
          provider={provider}
          usage={usageQuery.data}
          onRefresh={() => {
            void usageQuery.refetch();
          }}
          isFetching={usageQuery.isFetching}
        />
        <div className="min-h-0 overflow-y-auto">
          {usageQuery.isLoading ? (
            <UsageLoadingState />
          ) : usageQuery.isError ? (
            <UsageErrorState
              message={usageQuery.error.message}
              onRetry={() => {
                void usageQuery.refetch();
              }}
            />
          ) : !usageQuery.data || usageQuery.data.buckets.length === 0 ? (
            <UsageEmptyState />
          ) : (
            <div className="flex flex-col gap-4">
              {usageQuery.data.buckets.map((bucket) => (
                <BucketCard key={bucket.id} bucket={bucket} />
              ))}
            </div>
          )}
        </div>
      </div>
    </FormDialog>
  );
}

function UsageDialogHeader({
  provider,
  usage,
  onRefresh,
  isFetching,
}: {
  provider: ProviderView;
  usage: ProviderUsageLimitsResponse | undefined;
  onRefresh: () => void;
  isFetching: boolean;
}) {
  const { t: msg } = useTranslation("ui");
  const planType = usage?.plan_type ?? provider.auth_status.plan_type ?? null;
  const fetchedAtText = formatFetchedAt(usage?.fetched_at);

  return (
    <div>
      <div className="flex items-center justify-between gap-3 text-xs text-muted-foreground">
        <span className="inline-flex min-w-0 items-center gap-2">
          {fetchedAtText ? (
            <>
              <CalendarClockIcon className="size-3.5 shrink-0" />
              <span className="truncate">{msg("settings.updated")} {fetchedAtText}</span>
            </>
          ) : (
            <span aria-hidden="true" />
          )}
          {planType ? (
            <Badge size="meta" variant="info">
              {planType}
            </Badge>
          ) : null}
        </span>
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={onRefresh}
          disabled={isFetching}
          className="shrink-0"
          aria-label={msg("settings.refreshUsageLimits")}
        >
          <RefreshCcwIcon
            data-icon="inline-start"
            className={cn(isFetching && "animate-spin")}
          />
          {msg("settings.refresh")}
        </Button>
      </div>
    </div>
  );
}

function BucketCard({ bucket }: { bucket: UsageLimitBucket }) {
  const { t: msg } = useTranslation("ui");
  const tone = bucketTone(bucket);
  const noteEntries = bucketNoteEntries(bucket);
  const hasWindows = bucket.windows.length > 0;

  return (
    <section
      aria-label={msg("settings.usageLimit", { value0: bucket.label })}
      className={cn(
        "rounded-xl border border-border bg-card shadow-xs transition-colors",
        bucket.status === "exhausted" && "border-destructive/30 bg-destructive/5",
        bucket.status === "warning" && "border-chart-4/40",
      )}
    >
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-border/40 px-4 py-3">
        <div className="flex min-w-0 items-center gap-2.5">
          <span
            className={cn(
              "flex size-8 shrink-0 items-center justify-center rounded-md",
              tone.track,
              tone.text,
            )}
          >
            {bucket.unlimited ? (
              <InfinityIcon className="size-4" />
            ) : (
              <ActivityIcon className="size-4" />
            )}
          </span>
          <h3 className="truncate text-sm font-semibold text-foreground">
            {bucket.label}
          </h3>
        </div>
        <Badge
          size="meta"
          variant={STATUS_BADGE_VARIANTS[bucket.status]}
        >
          {STATUS_LABEL[bucket.status]}
        </Badge>
      </header>

      <div className="flex flex-col gap-3 p-4">
        {bucket.unlimited ? (
          <UnlimitedBlock />
        ) : hasWindows ? (
          <div className="flex flex-col gap-3">
            {bucket.windows.map((window, index) => (
              <UsageWindowRow
                key={`${bucket.id}-${window.name}-${index}`}
                window={window}
              />
            ))}
          </div>
        ) : (
          <p className="text-xs text-muted-foreground">
            {msg("settings.noWindowDetailsReturned")}
          </p>
        )}

        {noteEntries.length > 0 && (
          <ul className="flex flex-wrap items-center gap-x-4 gap-y-1.5 border-t border-border/40 pt-3 text-xs text-muted-foreground">
            {noteEntries.map((entry) => (
              <li
                key={entry.label}
                className="inline-flex items-center gap-1.5"
              >
                <entry.icon className="size-3.5" />
                <span>{entry.label}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

function UnlimitedBlock() {
  const { t: msg } = useTranslation("ui");
  return (
    <div className="flex items-center gap-2.5 rounded-lg border border-dashed border-border bg-muted/40 px-4 py-3 text-sm text-muted-foreground">
      <InfinityIcon className="size-4 text-foreground" />
      <span>{msg("settings.noUsageCapOnThisLimit")}</span>
    </div>
  );
}

function UsageWindowRow({ window }: { window: UsageLimitWindow }) {
  const { t: msg } = useTranslation("ui");
  const used = window.used_percent ?? null;
  const remaining = window.remaining_percent ?? null;
  const progressValue = used ?? (remaining == null ? null : 100 - remaining);
  const tone = getProgressTone(progressValue);
  const requestText =
    window.remaining_requests != null
      ? msg("settings.requestsLeft", { value0: window.remaining_requests, value1: window.total_requests != null ? `/${window.total_requests}` : "" })
      : null;
  const usedRequestText =
    window.used_requests != null && window.total_requests != null
      ? msg("settings.used", { value0: window.used_requests, value1: window.total_requests })
      : null;
  const resetText = formatUsageReset(window);

  const requestSummary = requestText ?? usedRequestText;

  return (
    <div className="rounded-lg border border-border/60 bg-background/40 p-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="text-sm font-medium text-foreground">
          {formatWindowLabel(window)}
        </span>
        {progressValue != null ? (
          <span className={cn("text-xs font-semibold", tone.text)}>
            {formatPercent(progressValue)} {msg("settings.usedSuffix")}
          </span>
        ) : null}
      </div>

      <Progress
        className="mt-2.5 h-2"
        value={
          progressValue != null
            ? Math.max(0, Math.min(100, progressValue))
            : null
        }
      />

      {requestSummary && (
        <p className="mt-2.5 text-xs text-muted-foreground">
          {requestSummary}
        </p>
      )}
      {resetText && (
        <p className="mt-1.5 inline-flex items-center gap-1.5 text-xs text-muted-foreground">
          <CalendarClockIcon className="size-3.5" />
          {msg("settings.resets")} {resetText}
        </p>
      )}
    </div>
  );
}

type NoteEntry = {
  label: string;
  icon: typeof ShieldCheckIcon;
};

function bucketNoteEntries(bucket: UsageLimitBucket): NoteEntry[] {
  const entries: NoteEntry[] = [];
  if (bucket.overage_allowed) {
    entries.push({ label: msg("settings.overageAllowed"), icon: ShieldCheckIcon });
  }
  if (bucket.overage_count) {
    entries.push({
      label: msg("settings.overageUsed", { value0: bucket.overage_count }),
      icon: AlertTriangleIcon,
    });
  }
  if (bucket.credits?.unlimited) {
    entries.push({ label: msg("settings.creditsUnlimited"), icon: CoinsIcon });
  } else if (bucket.credits?.balance) {
    entries.push({
      label: msg("settings.credits", { value0: bucket.credits.balance }),
      icon: CoinsIcon,
    });
  }
  return entries;
}

function UsageLoadingState() {
  return (
    <div className="grid gap-4">
      <Skeleton className="h-32 w-full" />
      <Skeleton className="h-32 w-full" />
    </div>
  );
}

function UsageEmptyState() {
  const { t: msg } = useTranslation("ui");
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-border bg-muted/30 px-6 py-12 text-center">
      <GaugeIcon className="size-7 text-muted-foreground" />
      <p className="text-sm font-medium text-foreground">
        {msg("settings.noUsageLimitsReturned")}
      </p>
      <p className="text-xs text-muted-foreground">
        {msg("settings.thisSubscriptionDoesnTExposeAnyUsage")}
      </p>
    </div>
  );
}

function UsageErrorState({
  message,
  onRetry,
}: {
  message: string;
  onRetry: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  return (
    <div className="flex flex-col items-center justify-center gap-3 rounded-xl border border-destructive/30 bg-destructive/5 px-6 py-10 text-center">
      <AlertTriangleIcon className="size-7 text-destructive" />
      <div>
        <p className="text-sm font-medium text-foreground">
          {msg("settings.couldnTLoadUsageLimits")}
        </p>
        <p className="mt-1 text-xs text-muted-foreground">{message}</p>
      </div>
      <Button type="button" variant="outline" size="sm" onClick={onRetry}>
        <RefreshCcwIcon data-icon="inline-start" />
        {msg("common.tryAgain")}
      </Button>
    </div>
  );
}
