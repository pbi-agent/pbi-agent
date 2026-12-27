import type { CSSProperties } from "react";
import { useTranslation } from "react-i18next";
import { ClockIcon, CopyIcon, DatabaseIcon, TriangleAlertIcon, ChevronRightIcon } from "lucide-react";
import { compactNumber, locale } from "@/i18n/format";
import { Card, CardContent, CardHeader, CardTitle } from "../ui/card";
import { Tooltip, TooltipTrigger, TooltipContent } from "../ui/tooltip";
import { formatSpanDuration } from "../session/runTrace";
import { repeats, isCall, stepTitle, tokenSplit, type Step } from "./runSteps";

type Props = { steps: Step[]; select: (step: Step) => void };
function Highlights({ steps, select }: Props) {
  const { t } = useTranslation("ui");
  const failure = steps.find((s) => s.status === "failed");
  const repeated = steps.find((s) => s.event.repeat_of != null);
  const group = repeated ? repeats(steps, repeated) : [];
  const total = group.every((s) => s.durationMs != null)
    ? formatSpanDuration(group.reduce((sum, s) => sum + (s.durationMs ?? 0), 0))
    : null;
  const slow = steps
    .filter((s) => isCall(s) && s.durationMs != null)
    .sort((a, b) => b.durationMs! - a.durationMs!)[0];
  const peak = steps
    .filter((s) => s.type === "chat" && (tokenSplit(s).fresh ?? 0) > 0)
    .sort((a, b) => tokenSplit(b).fresh! - tokenSplit(a).fresh!)[0];
  const findings = [
    {
      step: failure,
      icon: TriangleAlertIcon,
      label: t("runAnalysis.firstFailure"),
      value: failure && (failure.event.error_message?.split("\n")[0].slice(0, 100) || stepTitle(failure)),
    },
    {
      step: repeated,
      icon: CopyIcon,
      label: t("runAnalysis.repeatGroup", { times: group.length }),
      value: repeated && [total, stepTitle(repeated)].filter(Boolean).join(" · "),
    },
    {
      step: slow,
      icon: ClockIcon,
      label: t("runAnalysis.slow"),
      value: slow && `${formatSpanDuration(slow.durationMs!)} · ${stepTitle(slow)}`,
    },
    {
      step: peak,
      icon: DatabaseIcon,
      label: t("runAnalysis.peak"),
      value: peak && `${compactNumber(tokenSplit(peak).fresh!)} · ${peak.label}`,
    },
  ];
  return (
    <Card className="min-w-0">
      <CardHeader>
        <CardTitle>{t("runAnalysis.findings")}</CardTitle>
      </CardHeader>
      <CardContent>
        <div className="divide-y">
          {!findings.some((f) => f.step) && (
            <p className="text-muted-foreground">{t("runAnalysis.noMatch")}</p>
          )}
          {findings.map(
            ({ step, label, icon: Icon, value }) =>
              step && (
                <button
                  type="button"
                  key={label}
                  onClick={() => select(step)}
                  className="flex w-full cursor-pointer items-center gap-3 rounded-sm py-2 text-left hover:bg-muted"
                >
                  <Icon
                    className={
                      step.status === "failed"
                        ? "size-4 shrink-0 text-destructive"
                        : "size-4 shrink-0 text-muted-foreground"
                    }
                  />
                  <span className="min-w-0 flex-1">
                    <span className="block font-medium">{label}</span>
                    <span className="block truncate text-xs text-muted-foreground" title={value}>
                      {value}
                    </span>
                  </span>
                  <span className="text-xs text-muted-foreground">#{step.event.step_index}</span>
                  <ChevronRightIcon className="size-3" />
                </button>
              ),
          )}
        </div>
      </CardContent>
    </Card>
  );
}

function ModelInput({ steps, select }: Props) {
  const { t } = useTranslation("ui");
  const samples = steps.filter((s) => s.event.event_type === "model_call" && s.event.prompt_tokens != null);
  const max = Math.max(0, ...samples.map((s) => tokenSplit(s).input));
  return (
    <Card className="min-w-0">
      <CardHeader>
        <CardTitle>{t("runAnalysis.input")}</CardTitle>
        <div className="flex flex-wrap gap-3 text-xs text-muted-foreground">
          <span className="flex items-center gap-1">
            <span className="size-2 rounded-full bg-usage-blue" />
            {t("runAnalysis.cache")}
          </span>
          <span className="flex items-center gap-1">
            <span className="size-2 rounded-full bg-usage-amber" />
            {t("runAnalysis.fresh")}
          </span>
          {samples.some((s) => s.event.cached_input_tokens == null) && (
            <span className="flex items-center gap-1">
              <span className="size-2 rounded-full bg-muted-foreground" />
              {t("runAnalysis.unknownCache")}
            </span>
          )}
        </div>
      </CardHeader>
      <CardContent>
        {!max ? (
          <p className="py-10 text-center text-muted-foreground">{t("runAnalysis.noTokens")}</p>
        ) : (
          <div className="flex gap-2 text-xs text-muted-foreground">
            <div className="flex h-36 flex-col justify-between text-right">
              <span>{compactNumber(max)}</span>
              <span>{compactNumber(max / 2)}</span>
              <span>0</span>
            </div>
            <div className="flex flex-1 overflow-x-auto pb-2">
              {samples.map((step) => {
                const { input, cached, fresh } = tokenSplit(step);
                const text = `${t("runAnalysis.step", { number: step.event.step_index })} · ${input.toLocaleString(locale())} ${t("dashboard.tokens")}`;
                return (
                  <Tooltip key={step.id}>
                    <TooltipTrigger asChild>
                      <button
                        type="button"
                        aria-label={text}
                        onClick={() => select(step)}
                        className="min-w-8 flex-1 cursor-pointer hover:bg-muted/50"
                      >
                        <span className="relative flex h-36 flex-col-reverse items-center border-y">
                          <span className="absolute inset-x-0 top-1/2 -z-0 border-t border-dashed" />
                          <span
                            className="relative h-(--cache) w-3/4 max-w-12 bg-usage-blue data-unknown:bg-muted-foreground"
                            data-unknown={cached == null ? "" : undefined}
                            style={{ "--cache": `${(100 * (cached ?? input)) / max}%` } as CSSProperties}
                          />
                          <span
                            className="relative h-(--fresh) w-3/4 max-w-12 rounded-t-xs bg-usage-amber"
                            style={{ "--fresh": `${(100 * (fresh ?? 0)) / max}%` } as CSSProperties}
                          />
                        </span>
                        <span className="mt-1 block">#{step.event.step_index}</span>
                      </button>
                    </TooltipTrigger>
                    <TooltipContent>
                      <div className="grid gap-1">
                        <strong>{text}</strong>
                        <span>
                          {t("runAnalysis.cache")} · {cached?.toLocaleString(locale()) ?? "—"}
                        </span>
                        <span>
                          {t("runAnalysis.fresh")} · {fresh?.toLocaleString(locale()) ?? "—"}
                        </span>
                      </div>
                    </TooltipContent>
                  </Tooltip>
                );
              })}
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
export function RunHighlights(props: Props) {
  return (
    <div className="grid min-w-0 gap-4 @3xl:grid-cols-2">
      <Highlights {...props} />
      <ModelInput {...props} />
    </div>
  );
}
