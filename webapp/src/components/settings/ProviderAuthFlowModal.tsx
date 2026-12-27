import { useTranslation } from "react-i18next";
import { locale } from "@/i18n/format";
import { statusText } from "../shared/StatusPill";
import { useCallback, useEffect, useState } from "react";
import { CheckCircle2Icon, CopyIcon, ExternalLinkIcon, RefreshCcwIcon } from "lucide-react";
import {
  fetchProviderAuthFlow,
  pollProviderAuthFlow,
  startProviderAuthFlow,
} from "../../api";
import type {
  ConfigOptions,
  ProviderAuthFlowResponse,
  ProviderView,
} from "../../types";
import { Alert, AlertDescription } from "../ui/alert";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { FormDialog } from "../ui/form-dialog";
import { Field, FieldLabel } from "../ui/field";
import { ToggleGroup, ToggleGroupItem } from "../ui/toggle-group";

interface Props {
  provider: ProviderView;
  options: ConfigOptions;
  onClose: () => void;
  onCompleted: () => Promise<void>;
}

function expiryLabel(response: ProviderAuthFlowResponse | null): string | null {
  const timestamp = response?.session?.expires_at ?? response?.auth_status.expires_at;
  if (!timestamp) {
    return null;
  }
  return new Date(timestamp * 1000).toLocaleString(locale());
}

type AuthFlow = ProviderAuthFlowResponse["flow"];

function AuthorizationInstructions({ flow, copyFeedback, copyDeviceCode }: {
  flow: AuthFlow;
  copyFeedback: string | null;
  copyDeviceCode: () => Promise<void>;
}) {
  const { t: msg } = useTranslation("ui");
  if (flow.status !== "pending") return null;

  return (
    <>
      {flow.method === "browser" && flow.authorization_url && (
        <div className="flex min-w-0 flex-col gap-2">
          <div className="text-xs font-medium text-muted-foreground">{msg("settings.authorizationURL")}</div>
          <a
            href={flow.authorization_url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 text-sm break-all text-primary underline-offset-4 hover:underline"
          >
            <ExternalLinkIcon aria-hidden="true" />
            {msg("settings.openAuthorization")}
          </a>
          <div className="text-xs text-muted-foreground">
            {msg("settings.completeTheSignInInTheOpened")}
          </div>
        </div>
      )}

      {flow.method === "device" && (
        <div className="flex min-w-0 flex-col gap-2">
          <div className="text-xs font-medium text-muted-foreground">{msg("settings.verification")}</div>
          {flow.verification_url && (
            <a
              href={flow.verification_url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-sm break-all text-primary underline-offset-4 hover:underline"
            >
              {flow.verification_url}
            </a>
          )}
          {flow.user_code && (
            <div className="flex flex-wrap items-center gap-2">
              <code className="rounded-md bg-muted px-2 py-1 font-mono text-base font-semibold tracking-widest">{flow.user_code}</code>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => {
                  void copyDeviceCode();
                }}
              >
                <CopyIcon data-icon="inline-start" />
                {msg("settings.copyCode")}
              </Button>
            </div>
          )}
          {copyFeedback && (
            <div className="text-xs text-muted-foreground">{copyFeedback}</div>
          )}
        </div>
      )}
      <Alert>
        <AlertDescription>
          {msg("settings.waitingForAuthorizationThePageWillUpdate")}
        </AlertDescription>
      </Alert>
    </>
  );
}

function AuthorizationStatus({ flow, session, sessionExpires }: {
  flow: AuthFlow;
  session: ProviderAuthFlowResponse["session"];
  sessionExpires: string | null;
}) {
  const { t: msg } = useTranslation("ui");
  return (
    <>
      {flow.status === "failed" && flow.error_message && (
        <Alert variant="destructive">
          <AlertDescription>{flow.error_message}</AlertDescription>
        </Alert>
      )}

      {flow.status === "completed" && (
        <Alert>
          <CheckCircle2Icon />
          <AlertDescription>
            {msg("common.connected")}
            {session?.email ? ` ${msg("settings.as", { value0: session.email })}` : ""}
            {session?.plan_type ? ` (${session.plan_type})` : ""}.
            {sessionExpires ? ` ${msg("settings.expires", { value0: sessionExpires })}` : ""}
          </AlertDescription>
        </Alert>
      )}
    </>
  );
}

function AuthorizationDetails({ flow }: { flow: AuthFlow }) {
  const { t: msg } = useTranslation("ui");
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
      <span>{flow.method === "browser" ? msg("settings.browserFlow") : msg("settings.deviceCode")}</span>
      {flow.status === "failed" ? <Badge size="meta" variant="destructive">{msg("shared.failed")}</Badge> : <span>{statusText(flow.status)}</span>}
      {flow.backend && <span>{flow.backend}</span>}
    </div>
  );
}

export function ProviderAuthFlowModal({
  provider,
  options,
  onClose,
  onCompleted,
}: Props) {
  const { t: msg } = useTranslation("ui");
  const authModeMetadata =
    options.provider_metadata[provider.kind]?.auth_mode_metadata[provider.auth_mode];
  const methods = authModeMetadata?.supported_methods ?? [];
  const authModeLabel = authModeMetadata?.label ?? provider.auth_mode;
  const accountLabel = authModeMetadata?.account_label ?? authModeLabel;
  const [method, setMethod] = useState<"browser" | "device">(methods[0] ?? "device");
  const [flowResponse, setFlowResponse] =
    useState<ProviderAuthFlowResponse | null>(null);
  const [isStarting, setIsStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copyFeedback, setCopyFeedback] = useState<string | null>(null);

  useEffect(() => {
    if (!copyFeedback) {
      return undefined;
    }
    const timeout = window.setTimeout(() => setCopyFeedback(null), 1500);
    return () => window.clearTimeout(timeout);
  }, [copyFeedback]);

  const flow = flowResponse?.flow ?? null;
  const session = flowResponse?.session ?? null;
  const sessionExpires = expiryLabel(flowResponse);

  const handleFlowUpdate = useCallback(
    (nextResponse: ProviderAuthFlowResponse): void => {
      setFlowResponse(nextResponse);
      if (nextResponse.flow.status === "completed") {
        void onCompleted().catch((err: Error) => {
          setError(err.message);
        });
      }
    },
    [onCompleted],
  );

  useEffect(() => {
    if (!flow || flow.status !== "pending") {
      return undefined;
    }

    let cancelled = false;
    const delayMs = Math.max(flow.interval_seconds ?? 2, 1) * 1000;
    const pollOnce = async () => {
      try {
        const nextResponse =
          flow.method === "browser"
            ? await fetchProviderAuthFlow(provider.id, flow.flow_id)
            : await pollProviderAuthFlow(provider.id, flow.flow_id);
        if (cancelled) {
          return;
        }
        handleFlowUpdate(nextResponse);
        if (cancelled) {
          return;
        }
      } catch (err) {
        if (!cancelled) {
          setError((err as Error).message);
        }
      }
    };

    const timeout = window.setTimeout(() => {
      void pollOnce();
    }, delayMs);
    return () => {
      cancelled = true;
      window.clearTimeout(timeout);
    };
  }, [flow, handleFlowUpdate, provider.id]);

  async function handleStart(nextMethod: "browser" | "device") {
    setMethod(nextMethod);
    setIsStarting(true);
    setError(null);
    setCopyFeedback(null);

    try {
      const response = await startProviderAuthFlow(provider.id, nextMethod);
      setFlowResponse(response);
      if (nextMethod === "browser" && response.flow.authorization_url) {
        window.open(response.flow.authorization_url, "_blank", "noopener,noreferrer");
      }
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setIsStarting(false);
    }
  }

  async function copyDeviceCode() {
    if (!flow?.user_code) {
      return;
    }
    try {
      await navigator.clipboard.writeText(flow.user_code);
      setCopyFeedback(msg("settings.codeCopied"));
    } catch {
      setCopyFeedback(msg("common.copyFailed"));
    }
  }

  return (
    <FormDialog
      open
      onOpenChange={(open) => {
        if (!open && !isStarting) onClose();
      }}
      title={msg("settings.connect", { value0: authModeLabel })}
    >
      <div className="flex min-w-0 flex-col gap-4">
          <p className="sr-only">
            {msg("settings.authorize")} {provider.name} {msg("settings.withYour")} {accountLabel}.
          </p>
          <Alert>
            <AlertDescription>
              {msg("settings.signInWith")} {accountLabel} {msg("settings.for")} <strong>{provider.name}</strong>.
            </AlertDescription>
          </Alert>

          {methods.length > 1 && (
            <Field>
              <FieldLabel>{msg("settings.method")}</FieldLabel>
              <ToggleGroup
                type="single"
                value={method}
                onValueChange={(value) => {
                  if (value === "browser" || value === "device") setMethod(value);
                }}
                data-settings-auth-mode-tabs=""
                spacing={1}
                variant="outline"
              >
                {methods.map((value) => (
                  <ToggleGroupItem
                    key={value}
                    value={value}
                    disabled={isStarting}
                  >
                    {value === "browser" ? msg("common.browser") : msg("settings.deviceCode")}
                  </ToggleGroupItem>
                ))}
              </ToggleGroup>
            </Field>
          )}

          {!flow && (
            <Button
              type="button"
              className="self-start"
              onClick={() => {
                  void handleStart(method);
                }}
              disabled={isStarting}
            >
              {isStarting
                ? msg("settings.starting")
                : method === "browser"
                  ? msg("settings.startBrowserSignIn")
                  : msg("settings.generateDeviceCode")}
            </Button>
          )}

          {flow && (
            <div className="flex min-w-0 flex-col gap-3 rounded-lg border border-border p-3">
              <AuthorizationDetails flow={flow} />
              <AuthorizationInstructions
                flow={flow}
                copyFeedback={copyFeedback}
                copyDeviceCode={copyDeviceCode}
              />
              <AuthorizationStatus flow={flow} session={session} sessionExpires={sessionExpires} />

              <div className="flex flex-wrap items-center justify-end gap-2">
                {flow.status === "pending" && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      const next =
                        flow.method === "browser"
                          ? fetchProviderAuthFlow(provider.id, flow.flow_id)
                          : pollProviderAuthFlow(provider.id, flow.flow_id);
                      void next.then(
                        (response) => handleFlowUpdate(response),
                        (err: Error) => setError(err.message),
                      );
                    }}
                  >
                    <CheckCircle2Icon data-icon="inline-start" />
                    {msg("settings.checkStatus")}
                  </Button>
                )}
                {flow.status !== "completed" && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      void handleStart(method);
                    }}
                    disabled={isStarting}
                  >
                    <RefreshCcwIcon data-icon="inline-start" />
                    {isStarting ? msg("settings.restarting") : msg("settings.restartFlow")}
                  </Button>
                )}
                <Button
                  type="button"
                  size="sm"
                  onClick={onClose}
                  disabled={isStarting}
                >
                  {flow.status === "completed" ? msg("common.done") : msg("common.close")}
                </Button>
              </div>
            </div>
          )}

          {error && (
            <Alert variant="destructive">
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}
      </div>
    </FormDialog>
  );
}
