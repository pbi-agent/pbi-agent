import { useTranslation } from "react-i18next";
import { useEffect, useRef } from "react";
import { useLocation, useSearchParams } from "react-router-dom";
import { AlertTriangleIcon, XIcon } from "lucide-react";
import { SettingsNavigation, settingsDestination, settingsRoutes, extensionTabs } from "./SettingsNavigation";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../ui/tabs";
import { SettingsSection } from "./settings-layout";
import { changeKeepAwakeSettings, changeTodoSettings, fetchKeepAwakeSettings, fetchTodoSettings } from "../../api";
import type { ConfigBootstrapPayload, ProviderView } from "../../types";
import { useSettingsConfig } from "./useSettingsConfig";
import { useSettingsDialog, type SettingsTabId } from "../../hooks/useSettingsDialog";
import { Skeleton } from "../ui/skeleton";
import { Alert, AlertDescription } from "../ui/alert";
import { Button } from "../ui/button";
import { DeleteConfirmModal } from "./DeleteConfirmModal";
import { AppearanceSettingsSection } from "./AppearanceSettingsSection";
import { AgentsSettingsSection } from "./AgentsSettingsSection";
import { ChannelsSettingsSection } from "./ChannelsSettingsSection";
import { CommandsSettingsSection } from "./CommandsSettingsSection";
import { ComputerSettingsSection } from "./ComputerSettingsSection";
import { ModelProfilesSettingsSection } from "./ModelProfilesSettingsSection";
import { ModelProfileModal } from "./ModelProfileModal";
import { MaintenanceSettingsSection } from "./MaintenanceSettingsSection";
import { HooksSettingsSection } from "./HooksSettingsSection";
import { NotificationsSettingsSection } from "./NotificationsSettingsSection";
import { ProviderAuthFlowModal } from "./ProviderAuthFlowModal";
import { ProviderUsageLimitsDialog } from "./ProviderUsageLimitsDialog";
import { ProvidersSettingsSection } from "./ProvidersSettingsSection";
import { SessionPreferencesSection } from "./SessionPreferencesSection";
import { StoredSwitchSection } from "./StoredSwitchSection";
import { ProfileSettingsSection } from "./ProfileSettingsSection";
import { NewSessionsSection } from "./NewSessionsSection";
import { ToggleModelSection } from "./ToggleModelSection";
import { TaskModelSection } from "./TaskModelSection";
import { TitleSettingsSection } from "./TitleSettingsSection";
import { ProviderModal } from "./ProviderModal";
import { KitsSettingsSection } from "./KitsSettingsSection";
import { SkillsSettingsSection } from "./SkillsSettingsSection";
import { SpeechSettingsSection } from "./SpeechSettingsSection";

const NO_MESSAGES = "__no_commit_messages__";

function providerSupportsModelProfiles(
  provider: ProviderView,
  data: ConfigBootstrapPayload,
): boolean {
  return (
    data.options.provider_metadata[provider.kind]?.supports_model_profiles !==
    false
  );
}

function SettingsModals({
  modal,
  onClose,
  saveProvider,
  deleteProviderById,
  saveProfile,
  deleteProfileById,
  invalidateBoth,
  options,
  modelCapableProviders,
}: ReturnType<typeof useSettingsConfig>["modalProps"] & {
  options: ConfigBootstrapPayload["options"];
  modelCapableProviders: ProviderView[];
}) {
  const { t: msg } = useTranslation("ui");
  return (
    <>
      {modal.type === "create-provider" && (
        <ProviderModal
          options={options}
          onSave={(payload) => saveProvider(payload)}
          onClose={onClose}
        />
      )}
      {modal.type === "edit-provider" && (
        <ProviderModal
          provider={modal.provider}
          options={options}
          onSave={(payload) => saveProvider(payload, modal.provider.id)}
          onClose={onClose}
        />
      )}
      {modal.type === "delete-provider" && (
        <DeleteConfirmModal
          title={msg("settings.deleteProvider")}
          body={
            <>
              {msg("settings.deleteProviderQuestion")} <strong>{modal.provider.name}</strong>{msg("common.thisCannotBeUndone")}
            </>
          }
          onConfirm={() => deleteProviderById(modal.provider.id)}
          onClose={onClose}
        />
      )}
      {modal.type === "provider-auth" && (
        <ProviderAuthFlowModal
          provider={modal.provider}
          options={options}
          onClose={onClose}
          onCompleted={invalidateBoth}
        />
      )}
      {modal.type === "provider-usage" && (
        <ProviderUsageLimitsDialog
          provider={modal.provider}
          onClose={onClose}
        />
      )}
      {modal.type === "create-profile" && (
        <ModelProfileModal
          providers={modelCapableProviders}
          options={options}
          onSave={(payload) => saveProfile(payload)}
          onClose={onClose}
        />
      )}
      {modal.type === "edit-profile" && (
        <ModelProfileModal
          profile={modal.profile}
          providers={modelCapableProviders}
          options={options}
          onSave={(payload) => saveProfile(payload, modal.profile.id)}
          onClose={onClose}
        />
      )}
      {modal.type === "delete-profile" && (
        <DeleteConfirmModal
          title={msg("settings.deleteProfile")}
          body={
            <>
              {msg("settings.deleteProfileQuestion")} <strong>{modal.profile.name}</strong>{msg("common.thisCannotBeUndone")}
            </>
          }
          onConfirm={() => deleteProfileById(modal.profile.id)}
          onClose={onClose}
        />
      )}
    </>
  );
}

function SettingsNotices({ needsSetup, pageError }: {
  needsSetup: boolean;
  pageError: string | null;
}) {
  const { t: msg } = useTranslation("ui");
  if (!needsSetup && !pageError) return null;

  return (
    <div className="flex flex-col gap-3">
      {needsSetup && (
        <Alert>
          <AlertDescription>
            {msg("settings.addAProviderSignInIfPrompted")}
          </AlertDescription>
        </Alert>
      )}

      {pageError && (
        <Alert variant="destructive">
          <AlertTriangleIcon />
          <AlertDescription>{pageError}</AlertDescription>
        </Alert>
      )}
    </div>
  );
}

function useSettingsTab() {
  const { activeTab: lastTab, setActiveTab } = useSettingsDialog();
  const { state } = useLocation() as { state: unknown };
  const [params, setParams] = useSearchParams();
  const requested = params.get("tab");
  const activeTab = settingsRoutes.find((tab) => tab === requested) ?? lastTab;

  function selectTab(tab: SettingsTabId) {
    setActiveTab(tab);
    // Replace and keep the state: closing Settings goes back one entry to its origin.
    setParams({ tab }, { replace: true, state });
  }

  return [activeTab, selectTab] as const;
}

export function SettingsPage({ onClose }: { onClose?: () => void }) {
  const { t } = useTranslation(["settings", "navigation"]);
  const page = useRef<HTMLElement>(null);
  useEffect(() => { page.current?.focus(); }, []);
  useEffect(() => {
    // Listen after nested dialogs, selects and menus have handled Escape.
    function handleEscape(event: KeyboardEvent) {
      if (event.key !== "Escape" || event.defaultPrevented || event.repeat || event.isComposing) return;
      onClose?.();
    }
    window.addEventListener("keydown", handleEscape);
    return () => window.removeEventListener("keydown", handleEscape);
  }, [onClose]);

  return (
    <main ref={page} tabIndex={-1} aria-label={t("navigation:settings")} className="relative flex min-h-0 flex-1 flex-col p-2 outline-none md:p-5">
      <button
        type="button"
        tabIndex={-1}
        aria-hidden="true"
        data-settings-backdrop
        className="absolute inset-0 cursor-default"
        onClick={onClose}
      />
      <div className="relative flex min-h-0 w-full flex-1 flex-col overflow-hidden rounded-xl border bg-card text-card-foreground shadow-lg md:m-auto md:max-h-208 md:max-w-5xl">
        <header className="flex shrink-0 items-center justify-between border-b py-2 pr-3 pl-5">
          <h1 className="text-sm font-semibold">{t("navigation:settings")}</h1>
          <Button type="button" variant="ghost" size="icon-sm" onClick={onClose} aria-label={t("close")} aria-keyshortcuts="Escape" title={t("closeShortcut")}>
            <XIcon />
          </Button>
        </header>
        <SettingsContent />
      </div>
    </main>
  );
}

function SettingsContent() {
  const { t: msg } = useTranslation("ui");
  const { t } = useTranslation("settings");
  const [activeTab, setActiveTab] = useSettingsTab();
  const destination = settingsDestination(activeTab);
  const {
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
    modalProps,
  } = useSettingsConfig();

  const loaded = Boolean(configQuery.data);
  useEffect(() => {
    if (loaded) document.getElementById(`settings-${activeTab}`)?.scrollIntoView({ block: "nearest" });
  }, [activeTab, loaded]);

  if (!configQuery.data) {
    return (
      <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-auto p-5">
        {configQuery.isError ? (
          <Alert variant="destructive">
            <AlertTriangleIcon />
            <AlertDescription>{t("failed", { message: configQuery.error.message })}</AlertDescription>
          </Alert>
        ) : (
          <div className="flex flex-1 gap-8" role="status" aria-label={t("loading")}>
            <div className="hidden w-52 flex-col gap-3 md:flex">
              {Array.from({ length: 8 }, (_, index) => <Skeleton key={index} className="h-7 w-full" />)}
            </div>
            <div className="flex flex-1 flex-col gap-3">
              <Skeleton className="h-6 w-40" />
              {Array.from({ length: 4 }, (_, index) => <Skeleton key={index} className="h-16 w-full" />)}
            </div>
          </div>
        )}
      </div>
    );
  }

  const configData = configQuery.data;
  const {
    providers,
    model_profiles,
    commands,
    skills,
    agents,
    user_profile,
    active_profile_id,
    stt_provider_id,
    prompt_enhancement_profile_id,
    commit_message_profile_id,
    write_commit_messages,
    new_sessions_in_worktree,
    suggest_next_prompt,
    next_prompt_profile_id,
    maintenance,
    computer,
    options,
  } = configData;
  const modelCapableProviders = providers.filter((provider) =>
    providerSupportsModelProfiles(provider, configData),
  );

  return (
    <>
      <div className="flex min-h-0 flex-1 flex-col md:flex-row">
        <SettingsNavigation activeTab={activeTab} onSelect={setActiveTab} />
        <div key={destination === "extensions" ? destination : activeTab} className="flex min-h-0 min-w-0 flex-1 flex-col gap-4 overflow-y-auto overscroll-contain p-4 scrollbar-stable md:p-6">
          <SettingsNotices needsSetup={model_profiles.length === 0} pageError={pageError} />

          {destination === "preferences" && (
            <SettingsSection title={t("tabs.preferences")}>
              <AppearanceSettingsSection />
              <NewSessionsSection inWorktree={new_sessions_in_worktree} onSave={handleSetNewSessions} />
              <StoredSwitchSection
                id="todo"
                title={t("trackSteps")}
                description={t("todoDescription")}
                load={fetchTodoSettings}
                change={changeTodoSettings}
              />
              <SessionPreferencesSection />
              <StoredSwitchSection
                id="keep-awake"
                title={t("tabs.keep-awake")}
                description={t("keepAwakeDescription")}
                load={fetchKeepAwakeSettings}
                change={changeKeepAwakeSettings}
              />
            </SettingsSection>
          )}

          {activeTab === "profile" && (
            <ProfileSettingsSection
              profile={user_profile}
              draft={userProfileDraft?.profile ?? user_profile}
              onDraftChange={handleUserProfileDraftChange}
              onSave={handleSaveUserProfile}
            />
          )}

          {activeTab === "notifications" && <NotificationsSettingsSection />}

          {activeTab === "providers" && (
            <ProvidersSettingsSection
              providers={providers}
              options={options}
              busyProviderId={busyProviderId}
              onCreate={() => setModal({ type: "create-provider" })}
              onEdit={(provider) => setModal({ type: "edit-provider", provider })}
              onDelete={(provider) => setModal({ type: "delete-provider", provider })}
              onConnect={(provider) => setModal({ type: "provider-auth", provider })}
              onRefresh={(providerId) => {
                void handleRefreshProviderAuth(providerId);
              }}
              onDisconnect={(providerId) => {
                void handleDisconnectProviderAuth(providerId);
              }}
              onShowUsage={(provider) => setModal({ type: "provider-usage", provider })}
            />
          )}

          {activeTab === "speech" && (
            <SpeechSettingsSection
              providers={providers}
              options={options}
              sttProviderId={stt_provider_id}
              onSave={handleSetSttProvider}
            />
          )}

          {destination === "assignments" && (
            <SettingsSection title={t("tabs.assignments")}>
              <TaskModelSection
                id="settings-prompt-enhancement"
                title={msg("settings.promptEnhancement")}
                profiles={model_profiles}
                profileId={prompt_enhancement_profile_id}
                onSave={handleSetPromptEnhancementProfile}
              />
              <ToggleModelSection
                id="settings-prompt-suggestions"
                title={msg("settings.promptSuggestions")}
                description={msg("settings.promptSuggestionsDescription")}
                enabled={suggest_next_prompt}
                profiles={model_profiles}
                profileId={next_prompt_profile_id}
                onSave={handleSetNextPromptSuggestions}
              />
              <TitleSettingsSection
                enabled={configData.generate_titles}
                mode={configData.title_mode}
                profiles={model_profiles}
                profileId={configData.title_profile_id}
                onSave={handleSetTitleGeneration}
              />
              <TaskModelSection
                id="settings-commit-messages"
                title={msg("settings.commitMessages")}
                description={msg("settings.chooseTheModelProfileThatWritesCommit")}
                profiles={model_profiles}
                profileId={write_commit_messages ? commit_message_profile_id : NO_MESSAGES}
                extraOption={{ value: NO_MESSAGES, label: msg("settings.doNotWriteMessages") }}
                onSave={(profileId) => (
                  profileId === NO_MESSAGES
                    ? handleSetCommitMessages(false, commit_message_profile_id)
                    : handleSetCommitMessages(true, profileId)
                )}
              />
            </SettingsSection>
          )}

          {activeTab === "model-profiles" && (
            <ModelProfilesSettingsSection
              profiles={model_profiles}
              providers={modelCapableProviders}
              activeProfileId={active_profile_id}
              onSetActiveProfile={(profileId) => {
                void handleSetActiveProfile(profileId);
              }}
              onCreate={() => setModal({ type: "create-profile" })}
              onEdit={(profile) => setModal({ type: "edit-profile", profile })}
              onDelete={(profile) => setModal({ type: "delete-profile", profile })}
            />
          )}

          {destination === "extensions" && (
            <Tabs value={activeTab} onValueChange={(value) => {
              const tab = extensionTabs.find((id) => id === value);
              if (tab) setActiveTab(tab);
            }}>
              <TabsList aria-label={t("tabs.extensions")} className="mb-3 grid w-full grid-cols-2 group-data-horizontal/tabs:h-auto sm:grid-cols-4">
                {extensionTabs.map((tab) => (
                  <TabsTrigger key={tab} value={tab}>{t(`tabs.${tab}`)}</TabsTrigger>
                ))}
              </TabsList>
              <TabsContent value="commands"><CommandsSettingsSection commands={commands} /></TabsContent>
              <TabsContent value="skills"><SkillsSettingsSection skills={skills} /></TabsContent>
              <TabsContent value="agents"><AgentsSettingsSection agents={agents} /></TabsContent>
              <TabsContent value="kits"><KitsSettingsSection /></TabsContent>
            </Tabs>
          )}

          {activeTab === "hooks" && <HooksSettingsSection />}

          {activeTab === "channels" && <ChannelsSettingsSection />}

          {activeTab === "computer" && (
            <ComputerSettingsSection computer={computer} onSave={handleSaveComputer} />
          )}

          {activeTab === "maintenance" && (
            <MaintenanceSettingsSection
              maintenance={maintenance}
              onSave={handleSaveMaintenance}
            />
          )}
        </div>
      </div>
      <SettingsModals
        {...modalProps}
        options={options}
        modelCapableProviders={modelCapableProviders}
      />
    </>
  );
}
