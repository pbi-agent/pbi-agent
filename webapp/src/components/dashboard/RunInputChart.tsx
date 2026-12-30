import type { CSSProperties } from "react";
import { useTranslation } from "react-i18next";
import { compactNumber, locale } from "@/i18n/format";
import { Card, CardContent, CardHeader, CardTitle } from "../ui/card";
import { Tooltip, TooltipTrigger, TooltipContent } from "../ui/tooltip";
import { tokenSplit, type Step } from "./runSteps";

type Props = { steps: Step[]; select: (step: Step) => void };

export function RunInputChart({ steps, select }: Props) {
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
            <div className="flex h-36 @3xl:h-56 flex-col justify-between text-right">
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
                        <span className="relative flex h-36 @3xl:h-56 flex-col-reverse items-center border-y">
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
