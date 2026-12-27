import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import { useQuery } from "@tanstack/react-query";
import { useCallback, useMemo, useState } from "react";
import { fetchConfigBootstrap, transcribeSttAudio } from "../../api";
import { localSttDownloadPercent, useLocalSttStatus } from "../../hooks/useLocalSttStatus";
import type { LocalSttStatus, ProviderView } from "../../types";
import { LOCAL_STT_PROVIDER_ID } from "../../types";
import { resolveSavedProfileId } from "./ProfileSelector";
import type { useSessionMutations } from "./useSessionMutations";
import type { SessionRoute } from "./useSessionRoute";

function localSttUnavailableReason(status: LocalSttStatus | undefined): string {
  switch (status?.state) {
    case undefined:
      return msg("session.checkingTheOnDeviceSpeechModel");
    case "downloading":
      return msg("session.theOnDeviceSpeechModelIsDownloading", { value0: localSttDownloadPercent(status) });
    case "unsupported":
      return msg("session.onDeviceSpeechToTextIsNot");
    default:
      return msg("session.theOnDeviceSpeechModelIsNot");
  }
}

function providerHasCredentials(provider: ProviderView): boolean {
  if (provider.auth_mode === "api_key") {
    return provider.has_secret;
  }
  return provider.auth_status.session_status === "connected";
}

function useDictation(config: Awaited<ReturnType<typeof fetchConfigBootstrap>> | undefined) {
  const localSttStatus = useLocalSttStatus(
    config?.stt_provider_id === LOCAL_STT_PROVIDER_ID,
  );
  const { t: msg } = useTranslation("ui");
  const dictationAvailability = useMemo(() => {
    if (!config) {
      return {
        available: false,
        reason: msg("session.speechSettingsAreStillLoading"),
      };
    }

    const sttProviderId = config.stt_provider_id;
    if (!sttProviderId) {
      return {
        available: false,
        reason: msg("session.chooseASpeechToTextProviderIn"),
      };
    }

    if (sttProviderId === LOCAL_STT_PROVIDER_ID) {
      if (localSttStatus?.state === "ready") {
        return { available: true, reason: null };
      }
      return {
        available: false,
        reason: localSttUnavailableReason(localSttStatus),
      };
    }

    const provider = config.providers.find((item) => item.id === sttProviderId);
    if (!provider) {
      return {
        available: false,
        reason: msg("session.theSelectedSpeechToTextProviderIs"),
      };
    }

    if (!provider.supports_stt) {
      return {
        available: false,
        reason: msg("session.doesNotSupportSpeechToTextChoose", { value0: provider.name }),
      };
    }

    if (!providerHasCredentials(provider)) {
      return {
        available: false,
        reason: msg("session.addCredentialsForInSettingsToUse", { value0: provider.name }),
      };
    }

    return {
      available: true,
      reason: null,
    };
  }, [config, localSttStatus, msg]);
  const handleTranscribeDictation = useCallback(async (file: File) => {
    const result = await transcribeSttAudio(file);
    return result.text;
  }, []);

  return { dictationAvailability, handleTranscribeDictation };
}

function resolveProfile(
  config: Awaited<ReturnType<typeof fetchConfigBootstrap>> | undefined,
  { sessionState, routeSessionId, loadedSessionRecord }: SessionRoute,
  pendingProfileId: string | null, supportsImageInputs: boolean,
) {
  const modelProfiles = config?.model_profiles ?? [];
  const routeProfileId = routeSessionId ? loadedSessionRecord?.profile_id ?? "" : "";
  const runtimeProfileId = sessionState?.runtime?.profile_id ?? "";
  const initialBlankProfileId = config?.active_profile_id ?? modelProfiles[0]?.id ?? "";
  const selectedProfileId =
    pendingProfileId ?? (runtimeProfileId || (routeSessionId ? routeProfileId : initialBlankProfileId));
  const selectedSavedProfileId = resolveSavedProfileId(selectedProfileId, modelProfiles);
  const providerSupportsImages =
    sessionState?.runtime?.provider
      ? (
          config?.options.provider_metadata[sessionState.runtime.provider]?.supports_image_inputs
          ?? supportsImageInputs
        )
      : supportsImageInputs;
  return { modelProfiles, selectedProfileId, selectedSavedProfileId, providerSupportsImages };
}

export function useSessionProfile(
  route: SessionRoute, mutations: ReturnType<typeof useSessionMutations>,
  composerInputEnabled: boolean, supportsImageInputs: boolean,
) {
  const { sessionState, routeSessionId, isSubAgentRoute } = route;
  const { createSessionMutation, setSessionProfileMutation, setActiveProfileMutation, enhancePromptMutation } = mutations;
  const [pendingProfileId, setPendingProfileId] = useState<string | null>(null);
  const configQuery = useQuery({
    queryKey: ["config-bootstrap"],
    queryFn: fetchConfigBootstrap,
    staleTime: 30_000,
  });

  const profile = resolveProfile(configQuery.data, route, pendingProfileId, supportsImageInputs);
  const dictation = useDictation(configQuery.data);
  const profileSelectorDisabled =
    isSubAgentRoute
    || profile.modelProfiles.length === 0
    || Boolean(sessionState && !composerInputEnabled)
    || createSessionMutation.isPending
    || setSessionProfileMutation.isPending
    || setActiveProfileMutation.isPending;

  const handleEnhancePrompt = useCallback(async (text: string) => {
    const result = await enhancePromptMutation.mutateAsync({
      text,
      session_id: routeSessionId ?? sessionState?.sessionId ?? null,
    });
    return result.text;
  }, [enhancePromptMutation, routeSessionId, sessionState?.sessionId]);

  const handleProfileChange = async (nextProfileId: string) => {
    setPendingProfileId(nextProfileId);
    try {
      const sessionId = routeSessionId ?? sessionState?.sessionId ?? null;
      if (sessionId) {
        await setSessionProfileMutation.mutateAsync({
          sessionId,
          profileId: nextProfileId,
        });
        return;
      }
      const nextConfigRevision = configQuery.data?.config_revision;
      if (!nextConfigRevision) {
        throw new Error(msg("session.settingsAreNotLoadedYet"));
      }
      await setActiveProfileMutation.mutateAsync({
        profileId: nextProfileId,
        configRevision: nextConfigRevision,
      });
    } finally {
      setPendingProfileId(null);
    }
  };

  return {
    ...profile, ...dictation, profileSelectorDisabled, handleEnhancePrompt, handleProfileChange,
    isLoading: configQuery.isPending,
    suggestNextPrompt: configQuery.data?.suggest_next_prompt ?? true,
    worktreeByDefault: configQuery.data?.new_sessions_in_worktree ?? false,
  };
}
