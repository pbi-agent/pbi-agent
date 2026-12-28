import { msg } from "@/i18n";
import { useSettingsDialog } from "../../hooks/useSettingsDialog";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ApiError,
  createModelProfile,
  createProvider,
  deleteModelProfile,
  deleteProvider,
  fetchConfigBootstrap,
  logoutProviderAuth,
  refreshProviderAuth,
  setActiveModelProfile,
  setCommitMessages,
  setNewSessions,
  setTitleGeneration,
  setNextPromptSuggestions,
  setPromptEnhancementProfile,
  setSttProvider,
  updateComputerConfig,
  updateMaintenanceConfig,
  updateModelProfile,
  updateProvider,
  updateUserProfile,
} from "../../api";
import type {
  ComputerConfig,
  ConfigBootstrapPayload,
  ModelProfileView,
  ProviderView,
  UserProfile,
} from "../../types";
import type { ProfilePayload } from "./ModelProfileModal";
import type { ProviderPayload } from "./ProviderModal";

type ModalState =
  | { type: "none" }
  | { type: "create-provider" }
  | { type: "edit-provider"; provider: ProviderView }
  | { type: "delete-provider"; provider: ProviderView }
  | { type: "provider-auth"; provider: ProviderView }
  | { type: "provider-usage"; provider: ProviderView }
  | { type: "create-profile" }
  | { type: "edit-profile"; profile: ModelProfileView }
  | { type: "delete-profile"; profile: ModelProfileView };



function shouldPromptProviderAuth(provider: ProviderView): boolean {
  return provider.auth_mode !== "api_key";
}

export function useSettingsConfig() {
  const queryClient = useQueryClient();
  const [modal, setModal] = useState<ModalState>({ type: "none" });
  const [pageError, setPageError] = useState<string | null>(null);
  const [busyProviderId, setBusyProviderId] = useState<string | null>(null);
  const { userProfileDraft, setUserProfileDraft } = useSettingsDialog();

  const configQuery = useQuery({
    queryKey: ["config-bootstrap"],
    queryFn: fetchConfigBootstrap,
    staleTime: 30_000,
  });

  function getRevision(): string {
    return (
      queryClient.getQueryData<ConfigBootstrapPayload>(["config-bootstrap"])
        ?.config_revision ?? ""
    );
  }

  async function invalidateBoth() {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["config-bootstrap"] }),
      queryClient.invalidateQueries({ queryKey: ["bootstrap"] }),
    ]);
  }

  function handleStale() {
    void queryClient.refetchQueries({ queryKey: ["config-bootstrap"] });
  }

  function wrapStale(err: unknown): never {
    if (err instanceof ApiError && err.status === 409) {
      if (err.message.includes("Config has changed")) {
        handleStale();
        throw new Error(msg("shared.stale"));
      }
      throw err;
    }
    throw err;
  }

  async function saveProvider(
    payload: ProviderPayload,
    existingId?: string,
  ): Promise<void> {
    try {
      const response = existingId
        ? await updateProvider(existingId, payload, getRevision())
        : await createProvider(payload, getRevision());
      if (existingId) {
        await invalidateBoth();
        setModal({ type: "none" });
        return;
      }

      await invalidateBoth();
      if (shouldPromptProviderAuth(response.provider)) {
        setModal({ type: "provider-auth", provider: response.provider });
        return;
      }
      setModal({ type: "none" });
    } catch (err) {
      wrapStale(err);
    }
  }

  async function deleteProviderById(providerId: string): Promise<void> {
    try {
      await deleteProvider(providerId, getRevision());
      await invalidateBoth();
      setModal({ type: "none" });
    } catch (err) {
      wrapStale(err);
    }
  }

  async function handleRefreshProviderAuth(providerId: string): Promise<void> {
    setPageError(null);
    setBusyProviderId(providerId);
    try {
      await refreshProviderAuth(providerId);
      await invalidateBoth();
    } catch (err) {
      setPageError((err as Error).message);
    } finally {
      setBusyProviderId(null);
    }
  }

  async function handleDisconnectProviderAuth(providerId: string): Promise<void> {
    setPageError(null);
    setBusyProviderId(providerId);
    try {
      await logoutProviderAuth(providerId);
      await invalidateBoth();
    } catch (err) {
      setPageError((err as Error).message);
    } finally {
      setBusyProviderId(null);
    }
  }

  async function saveProfile(
    payload: ProfilePayload,
    existingId?: string,
  ): Promise<void> {
    try {
      if (existingId) {
        await updateModelProfile(existingId, payload, getRevision());
      } else {
        await createModelProfile(payload, getRevision());
      }
      await invalidateBoth();
      setModal({ type: "none" });
    } catch (err) {
      wrapStale(err);
    }
  }

  async function deleteProfileById(profileId: string): Promise<void> {
    try {
      await deleteModelProfile(profileId, getRevision());
      await invalidateBoth();
      setModal({ type: "none" });
    } catch (err) {
      wrapStale(err);
    }
  }

  async function handleSetActiveProfile(profileId: string | null): Promise<void> {
    setPageError(null);
    try {
      await setActiveModelProfile(profileId, getRevision());
      await invalidateBoth();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        handleStale();
        setPageError(msg("shared.stale"));
      } else {
        setPageError((err as Error).message);
      }
    }
  }

  async function handleSetSttProvider(providerId: string | null): Promise<void> {
    try {
      await setSttProvider(providerId, getRevision());
      await invalidateBoth();
    } catch (err) {
      wrapStale(err);
    }
  }

  async function handleSetPromptEnhancementProfile(
    profileId: string | null,
  ): Promise<void> {
    try {
      await setPromptEnhancementProfile(profileId, getRevision());
      await invalidateBoth();
    } catch (err) {
      wrapStale(err);
    }
  }

  async function handleSetCommitMessages(enabled: boolean, profileId: string | null): Promise<void> {
    try {
      await setCommitMessages(enabled, profileId, getRevision());
      await invalidateBoth();
    } catch (err) {
      wrapStale(err);
    }
  }

  async function handleSetTitleGeneration(settings: Parameters<typeof setTitleGeneration>[0]): Promise<void> {
    try {
      await setTitleGeneration(settings, getRevision());
      await invalidateBoth();
    } catch (err) {
      wrapStale(err);
    }
  }

  async function handleSetNextPromptSuggestions(enabled: boolean, profileId: string | null): Promise<void> {
    try {
      await setNextPromptSuggestions(enabled, profileId, getRevision());
      await invalidateBoth();
    } catch (err) {
      wrapStale(err);
    }
  }

  async function handleSetNewSessions(inWorktree: boolean): Promise<void> {
    try {
      await setNewSessions(inWorktree, getRevision());
      await invalidateBoth();
    } catch (err) {
      wrapStale(err);
    }
  }

  async function handleSaveMaintenance(retentionDays: number): Promise<void> {
    try {
      await updateMaintenanceConfig(retentionDays, getRevision());
      await invalidateBoth();
    } catch (err) {
      wrapStale(err);
    }
  }

  async function handleSaveComputer(computer: ComputerConfig): Promise<void> {
    try {
      await updateComputerConfig(computer, getRevision());
      await invalidateBoth();
    } catch (err) {
      wrapStale(err);
    }
  }

  async function handleSaveUserProfile(
    profile: ConfigBootstrapPayload["user_profile"],
  ): Promise<void> {
    try {
      await updateUserProfile(
        profile,
        userProfileDraft?.sourceRevision ?? getRevision(),
      );
      await invalidateBoth();
      setUserProfileDraft(null);
    } catch (err) {
      if (
        err instanceof ApiError &&
        err.status === 409 &&
        err.message.includes("Config has changed")
      ) {
        await queryClient.refetchQueries({ queryKey: ["config-bootstrap"] });
        const latestRevision = getRevision();
        setUserProfileDraft((current) =>
          current ? { ...current, sourceRevision: latestRevision } : current,
        );
        throw new Error(msg("shared.stale"));
      }
      wrapStale(err);
    }
  }

  function handleUserProfileDraftChange(profile: UserProfile) {
    setUserProfileDraft((current) => ({
      profile,
      sourceRevision: current?.sourceRevision ?? getRevision(),
    }));
  }

  return {
    configQuery,
    pageError,
    busyProviderId,
    userProfileDraft,
    setModal,
    handleRefreshProviderAuth,
    handleDisconnectProviderAuth,
    handleSetActiveProfile,
    handleSetSttProvider,
    handleSetPromptEnhancementProfile,
    handleSetCommitMessages,
    handleSetNewSessions,
    handleSetTitleGeneration,
    handleSetNextPromptSuggestions,
    handleSaveMaintenance,
    handleSaveComputer,
    handleSaveUserProfile,
    handleUserProfileDraftChange,
    modalProps: {
      modal,
      onClose: () => setModal({ type: "none" }),
      saveProvider,
      deleteProviderById,
      saveProfile,
      deleteProfileById,
      invalidateBoth,
    },
  };
}
