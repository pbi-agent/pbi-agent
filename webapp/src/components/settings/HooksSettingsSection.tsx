import { useTranslation } from "react-i18next";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ShieldAlertIcon, ShieldCheckIcon } from "lucide-react";
import { disableHook, enableHook, fetchHooks, trustHook } from "../../api";
import type { HookListPayload, HookView } from "../../types";
import { EmptyState } from "../shared/EmptyState";
import { LoadingSpinner } from "../shared/LoadingSpinner";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import type * as React from "react";
import { cn } from "../../lib/utils";
import {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "../ui/card";
import {
  SettingsPanel,
  SettingsSection,
} from "./settings-layout";
import { Alert, AlertDescription } from "../ui/alert";

export function HooksSettingsSection() {
  const { t: msg } = useTranslation("ui");
  const queryClient = useQueryClient();
  const hooksQuery = useQuery({
    queryKey: ["hooks"],
    queryFn: fetchHooks,
    staleTime: 10_000,
  });
  const mutation = useMutation({
    mutationFn: async (action: {
      type: "trust" | "enable" | "disable";
      key: string;
    }) => {
      if (action.type === "trust") return trustHook(action.key);
      if (action.type === "enable") return enableHook(action.key);
      return disableHook(action.key);
    },
    onSuccess: (data) => {
      queryClient.setQueryData<HookListPayload>(["hooks"], data);
      void queryClient.invalidateQueries({ queryKey: ["bootstrap"] });
    },
  });

  const data = hooksQuery.data;
  return (
    <SettingsSection>
      <SettingsPanel
        title="Hooks"
        description={msg("settings.reviewDeclarativeCommandHooksBeforeTheyCan")}
      >
        {hooksQuery.isLoading ? (
          <div className="flex items-center gap-2 text-sm text-muted-foreground">
            <LoadingSpinner size="sm" />
            <span>{msg("settings.loadingHooks")}</span>
          </div>
        ) : hooksQuery.isError || !data ? (
          <Alert variant="destructive">
            <AlertDescription>
              {msg("settings.failedToLoadHooks")}{" "}
              {(hooksQuery.error as Error)?.message ?? msg("settings.unknownError")}
            </AlertDescription>
          </Alert>
        ) : (
          <>
            {data.trust_bypass_active && (
              <Alert>
                <ShieldAlertIcon />
                <AlertDescription>
                  {msg("settings.dangerousHookTrustBypassIsActiveUntrusted")}
                </AlertDescription>
              </Alert>
            )}
            {data.diagnostics.length > 0 && (
              <Alert variant="destructive">
                <AlertDescription>
                  {data.diagnostics.join("\n")}
                </AlertDescription>
              </Alert>
            )}
            {data.hooks.length === 0 ? (
              <EmptyState
                title={msg("settings.noHooksFound")}
                description={msg("settings.hooksRunYourOwnCommandsAtSet")}
              />
            ) : (
              <div className="flex flex-col gap-2">
                {data.hooks.map((hook) => (
                  <HookCard
                    key={hook.key}
                    hook={hook}
                    busy={mutation.isPending}
                    onAction={(type) =>
                      mutation.mutate({ type, key: hook.key })
                    }
                  />
                ))}
              </div>
            )}
          </>
        )}
      </SettingsPanel>
    </SettingsSection>
  );
}

const TRUST_STATUSES = ["trusted", "untrusted", "modified", "disabled", "managed"] as const;

function isTrustStatus(value: string): value is (typeof TRUST_STATUSES)[number] {
  return (TRUST_STATUSES as readonly string[]).includes(value);
}

function HookCard({
  hook,
  busy,
  onAction,
}: {
  hook: HookView;
  busy: boolean;
  onAction: (type: "trust" | "enable" | "disable") => void;
}) {
  const { t: msg } = useTranslation("ui");
  const needsReview =
    hook.trust_status === "untrusted" || hook.trust_status === "modified";
  const details: Array<[string, React.ReactNode, boolean?]> = [
    [msg("common.command"), hook.command],
    [msg("settings.timeout"), `${hook.timeout}s`],
    [msg("settings.hash"), hook.current_hash, true],
    [msg("settings.sourcePath"), hook.source_path],
  ];
  if (hook.status_message)
    details.splice(1, 0, [msg("settings.statusMessage"), hook.status_message]);
  if (hook.diagnostics.length > 0)
    details.push([msg("settings.diagnostics"), hook.diagnostics.join("\n")]);
  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle>{hook.event}</CardTitle>
        <CardDescription>
          <span className="flex flex-wrap gap-x-4">
            <span>{msg("settings.matches", { matcher: hook.matcher || msg("settings.everything") })}</span>
            <span>{hook.source}</span>
          </span>
        </CardDescription>
        <CardAction>
          <div className="flex items-center gap-2 text-muted-foreground">
            <Badge
              size="meta"
              variant={
                needsReview
                  ? "warning"
                  : hook.runnable
                    ? "success"
                    : "secondary"
              }
            >
              {hook.managed ? msg("settings.managed") : isTrustStatus(hook.trust_status) ? msg(`settings.${hook.trust_status}`) : hook.trust_status}
            </Badge>
            {hook.runnable ? (
              <ShieldCheckIcon className="size-4" aria-hidden="true" />
            ) : (
              <ShieldAlertIcon className="size-4" aria-hidden="true" />
            )}
          </div>
        </CardAction>
      </CardHeader>
      <CardContent>
        <dl className="grid gap-2 text-sm">
          {details.map(([label, value, mono]) => (
            <div key={label} className="grid min-w-0 gap-0.5">
              <dt className="text-xs text-muted-foreground">{label}</dt>
              <dd
                className={cn(
                  "min-w-0 break-words whitespace-pre-wrap",
                  mono && "font-mono text-xs",
                )}
              >
                {value}
              </dd>
            </div>
          ))}
        </dl>
      </CardContent>
      {!hook.managed && (
        <CardFooter>
          <div className="flex flex-wrap justify-end gap-2 w-full">
            {needsReview && (
              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={busy}
                onClick={() => onAction("trust")}
              >
                {msg("settings.trustCurrentHash")}
              </Button>
            )}
            <Button
              type="button"
              size="sm"
              variant="ghost"
              disabled={busy}
              onClick={() => onAction(hook.enabled ? "disable" : "enable")}
            >
              {hook.enabled ? msg("settings.disable") : msg("settings.enable")}
            </Button>
          </div>
        </CardFooter>
      )}
    </Card>
  );
}
