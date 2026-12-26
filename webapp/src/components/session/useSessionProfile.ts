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
      return "Checking the on-device speech model.";
    case "downloading":
      return `The on-device speech model is downloading (${localSttDownloadPercent(status)}%).`;
    case "unsupported":
      return "On-device speech-to-text is not available on this platform. Choose another provider in Settings.";
    default:
      return "The on-device speech model is not installed. Open Speech-to-text in Settings to download it.";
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
  const dictationAvailability = useMemo(() => {
    if (!config) {
      return {
        available: false,
        reason: "Speech settings are still loading.",
      };
    }

    const sttProviderId = config.stt_provider_id;
    if (!sttProviderId) {
      return {
        available: false,
        reason: "Choose a speech-to-text provider in Settings to use dictation.",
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
        reason: "The selected speech-to-text provider is unavailable. Choose a provider in Settings.",
      };
    }

    if (!provider.supports_stt) {
      return {
        available: false,
        reason: `${provider.name} does not support speech-to-text. Choose another provider in Settings.`,
      };
    }

    if (!providerHasCredentials(provider)) {
      return {
        available: false,
        reason: `Add credentials for ${provider.name} in Settings to use dictation.`,
      };
    }

    return {
      available: true,
      reason: null,
    };
  }, [config, localSttStatus]);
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
        throw new Error("Settings are not loaded yet.");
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
    worktreeByDefault: configQuery.data?.new_sessions_in_worktree ?? false,
  };
}
