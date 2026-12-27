import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import { useEffect, useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { startLocalSttDownload } from "../../api";
import {
  LOCAL_STT_STATUS_QUERY_KEY,
  localSttDownloadPercent,
  useLocalSttStatus,
} from "../../hooks/useLocalSttStatus";
import { LOCAL_STT_PROVIDER_ID } from "../../types";
import type { ConfigOptions, LocalSttStatus, ProviderView } from "../../types";
import { EMPTY_SELECT_VALUE, fromSelectValue, toSelectValue } from "../../lib/selectValues";
import { EmptyState } from "../shared/EmptyState";
import { Alert, AlertDescription } from "../ui/alert";
import { Button } from "../ui/button";
import { Progress } from "../ui/progress";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../ui/select";
import { SettingsPanel, SettingsSection } from "./settings-layout";

function providerKindLabel(providerKind: string, options: ConfigOptions): string {
  return options.provider_metadata[providerKind]?.label ?? providerKind;
}

function providerSupportsStt(
  provider: ProviderView,
): boolean {
  return provider.supports_stt;
}

function providerHasCredentials(provider: ProviderView): boolean {
  if (provider.auth_mode === "api_key") {
    return provider.has_secret;
  }
  return provider.auth_status.session_status === "connected";
}

function providerOptionLabel(
  provider: ProviderView,
  options: ConfigOptions,
): string {
  return `${provider.name} (${providerKindLabel(provider.kind, options)})`;
}



function formatMegabytes(bytes: number): string {
  return msg("settings.mb", { value0: Math.round(bytes / 1_000_000) });
}

function LocalSttStatusNotice({
  status,
  onDownload,
}: {
  status: LocalSttStatus | undefined;
  onDownload: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  if (!status) return null;
  if (status.state === "ready") {
    return (
      <Alert>
        <AlertDescription>
          {msg("settings.theSpeechModelIsInstalledAudioIs")}
        </AlertDescription>
      </Alert>
    );
  }
  if (status.state === "downloading") {
    const percent = localSttDownloadPercent(status);
    return (
      <Alert>
        <AlertDescription>
          <div className="flex flex-col gap-2">
            <span>
              {msg("settings.downloadingTheSpeechModel")} {percent}{msg("settings.of")}{" "}
              {formatMegabytes(status.total_bytes)}. {msg("shared.dictation")}
            </span>
            <Progress value={percent} aria-label={msg("settings.speechModelDownload")} />
          </div>
        </AlertDescription>
      </Alert>
    );
  }
  if (status.state === "unsupported") {
    return (
      <Alert variant="destructive">
        <AlertDescription>
          {msg("settings.onDeviceSpeechToTextIsNot")}
        </AlertDescription>
      </Alert>
    );
  }
  return (
    <Alert variant={status.state === "failed" ? "destructive" : "default"}>
      <AlertDescription>
        <div className="flex flex-wrap items-center gap-3">
          <span className="min-w-0 flex-1">
            {status.state === "failed"
              ? msg("settings.theSpeechModelDownloadFailed", { value0: status.error ?? msg("settings.unknownErrorInline") })
              : msg("settings.theSpeechModelIsNotInstalledYet", { value0: formatMegabytes(status.total_bytes) })}
          </span>
          <Button type="button" variant="outline" size="sm" onClick={onDownload}>
            {status.state === "failed" ? msg("settings.retryDownload") : msg("common.download")}
          </Button>
        </div>
      </AlertDescription>
    </Alert>
  );
}

export function SpeechSettingsSection({
  providers,
  options,
  sttProviderId,
  onSave,
}: {
  providers: ProviderView[];
  options: ConfigOptions;
  sttProviderId: string | null;
  onSave: (providerId: string | null) => Promise<void>;
}) {
  const { t: msg } = useTranslation("ui");
  const [selectedProviderId, setSelectedProviderId] = useState(
    sttProviderId ?? "",
  );
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setSelectedProviderId(sttProviderId ?? "");
    setError(null);
  }, [sttProviderId]);

  const sttProviders = useMemo(
    () => providers.filter(providerSupportsStt),
    [providers],
  );
  const credentialedProviders = useMemo(
    () => sttProviders.filter(providerHasCredentials),
    [sttProviders],
  );
  const missingCredentialProviders = useMemo(
    () => sttProviders.filter((provider) => !providerHasCredentials(provider)),
    [sttProviders],
  );

  const queryClient = useQueryClient();
  const localStatus = useLocalSttStatus();
  const localSelected = sttProviderId === LOCAL_STT_PROVIDER_ID;
  const localSelectable = Boolean(
    localStatus && localStatus.state !== "unsupported",
  );

  const activeProvider = sttProviderId
    ? providers.find((provider) => provider.id === sttProviderId)
    : null;
  const activeProviderUnavailable = Boolean(
    sttProviderId &&
      !localSelected &&
      !credentialedProviders.some((provider) => provider.id === sttProviderId),
  );
  const showSelector =
    credentialedProviders.length > 0 || localSelectable || Boolean(sttProviderId);

  async function refreshLocalStatus() {
    await queryClient.invalidateQueries({ queryKey: LOCAL_STT_STATUS_QUERY_KEY });
  }

  async function handleLocalDownload() {
    setError(null);
    try {
      queryClient.setQueryData(
        LOCAL_STT_STATUS_QUERY_KEY,
        await startLocalSttDownload(),
      );
      await refreshLocalStatus();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function handleProviderChange(providerId: string) {
    setSelectedProviderId(providerId);
    setIsSaving(true);
    setError(null);
    try {
      await onSave(providerId || null);
      if (providerId === LOCAL_STT_PROVIDER_ID) {
        // Selecting the local engine starts its download on the server.
        await refreshLocalStatus();
      }
    } catch (err) {
      setError((err as Error).message);
      setSelectedProviderId(sttProviderId ?? "");
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <SettingsSection>
      <SettingsPanel
        title={msg("settings.speechToText")}
        description={msg("settings.chooseASavedProviderOrTheOn")}
      >
          {showSelector ? (
            <>
              <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between" data-settings-active-control>
                <span className="text-sm font-medium">
                  {msg("settings.activeDefault")}
                </span>
                <Select
                  value={toSelectValue(selectedProviderId)}
                  disabled={isSaving}
                  onValueChange={(value) =>
                    void handleProviderChange(fromSelectValue(value))
                  }
                >
                  <SelectTrigger
                    id="stt-provider"
                    aria-label={msg("settings.speechToTextProvider")}
                    data-settings-active-select=""
                    className="w-full min-w-0 sm:w-64"
                  >
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value={EMPTY_SELECT_VALUE}>
                      {msg("settings.noSpeechProvider")}
                    </SelectItem>
                  {(localSelectable || localSelected) && (
                    <SelectItem
                      value={LOCAL_STT_PROVIDER_ID}
                      disabled={!localSelectable}
                    >
                      {msg("shared.onDevice")}
                    </SelectItem>
                  )}
                  {activeProviderUnavailable && sttProviderId && (
                    <SelectItem value={sttProviderId} disabled>
                      {activeProvider
                        ? msg("settings.credentialsNeeded", { value0: providerOptionLabel(activeProvider, options) })
                        : msg("settings.unavailable", { value0: sttProviderId })}
                    </SelectItem>
                  )}
                  {credentialedProviders.map((provider) => (
                    <SelectItem key={provider.id} value={provider.id}>
                      {providerOptionLabel(provider, options)}
                    </SelectItem>
                  ))}
                  </SelectContent>
                </Select>
              </div>

              {localSelected && (
                <LocalSttStatusNotice
                  status={localStatus}
                  onDownload={() => void handleLocalDownload()}
                />
              )}

              {activeProviderUnavailable && (
                <Alert>
                  <AlertDescription>
                    {msg("settings.theSelectedSpeechProviderIsNotReady")}
                  </AlertDescription>
                </Alert>
              )}
            </>
          ) : (
            <EmptyState
              title={msg("settings.noSpeechToTextProviderReady")}
              description={msg("settings.addOpenAIXAIGoogleDeepgramOrElevenLabs")}
            />
          )}

          {missingCredentialProviders.length > 0 && (
            <Alert>
              <AlertDescription>
                {msg("settings.theseSpeechCapableProvidersNeedCredentialsBefore")}{" "}
                {missingCredentialProviders
                  .map((provider) => providerOptionLabel(provider, options))
                  .join(", ")}
                .
              </AlertDescription>
            </Alert>
          )}

          {error && (
            <Alert variant="destructive">
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}
      </SettingsPanel>
    </SettingsSection>
  );
}