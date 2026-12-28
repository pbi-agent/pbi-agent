import { useTranslation } from "react-i18next";
import { useEffect, useRef, useState } from "react";
import { useLocation, useSearchParams } from "react-router-dom";
import {
  AlertTriangleIcon, Bell, Bot, Boxes, Cable, ChevronDown, Database, GitCommitHorizontal, Layers, CornerDownRight,
  MessageSquarePlus, MessagesSquare, Mic, Monitor, Palette, Plug, Search, Sparkles, Terminal,
  TextCursorInput, UserRound, WandSparkles, XIcon, type LucideIcon,
} from "lucide-react";
import type { ConfigBootstrapPayload, ProviderView } from "../../types";
import { useSettingsConfig } from "./useSettingsConfig";
import { useSettingsDialog, type SettingsTabId } from "../../hooks/useSettingsDialog";
import { cn } from "@/lib/utils";
import { InputGroup, InputGroupAddon, InputGroupInput } from "../ui/input-group";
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

const SETTINGS_NAV_GROUPS: Array<{
  id: "general" | "models" | "project" | "desktop" | "data";
  items: Array<{ id: SettingsTabId; icon: LucideIcon }>;
}> = [
  {
    id: "general",
    items: [
      { id: "profile", icon: UserRound },
      { id: "new-sessions", icon: MessageSquarePlus },
    ],
  },
  {
    id: "models",
    items: [
      { id: "providers", icon: Plug },
      { id: "model-profiles", icon: Layers },
      { id: "speech", icon: Mic },
      { id: "prompt-enhancement", icon: WandSparkles },
      { id: "prompt-suggestions", icon: CornerDownRight },
      { id: "titles", icon: TextCursorInput },
      { id: "commit-messages", icon: GitCommitHorizontal },
    ],
  },
  {
    id: "project",
    items: [
      { id: "commands", icon: Terminal },
      { id: "skills", icon: Sparkles },
      { id: "agents", icon: Bot },
      { id: "kits", icon: Boxes },
      { id: "hooks", icon: Cable },
      { id: "channels", icon: MessagesSquare },
    ],
  },
  {
    id: "desktop",
    items: [
      { id: "appearance", icon: Palette },
      { id: "notifications", icon: Bell },
      { id: "computer", icon: Monitor },
    ],
  },
  {
    id: "data",
    items: [
      { id: "maintenance", icon: Database },
    ],
  },
];

function normalizeSectionSearch(text: string) {
  return text.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "");
}

function SettingsNavigation({ activeTab, onSelect }: {
  activeTab: SettingsTabId;
  onSelect: (tab: SettingsTabId) => void;
}) {
  const { t } = useTranslation("settings");
  const [query, setQuery] = useState("");
  const [expanded, setExpanded] = useState(false);
  const toggle = useRef<HTMLButtonElement>(null);
  const selected = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!query) selected.current?.scrollIntoView?.({ block: "nearest" });
  }, [activeTab, expanded, query]);
  const filter = normalizeSectionSearch(query.trim());
  const groups = SETTINGS_NAV_GROUPS.map(({ id, items }) => {
    const label = t(`groups.${id}`);
    return {
      id,
      label,
      items: items.map((item) => ({ ...item, label: t(`tabs.${item.id}`) }))
        .filter((item) => normalizeSectionSearch(`${label} ${item.label}`).includes(filter)),
    };
  }).filter((group) => group.items.length);
  const current = t(`tabs.${activeTab}`);

  function select(tab: SettingsTabId) {
    onSelect(tab);
    setQuery("");
    if (expanded) {
      setExpanded(false);
      toggle.current?.focus();
    }
  }

  return (
    <aside aria-label={t("sections")} className="flex max-h-3/5 min-h-0 shrink-0 flex-col border-b bg-muted/40 md:max-h-none md:w-60 md:border-r md:border-b-0">
      <Button ref={toggle} aria-label={t("choose", { section: current })} variant="ghost" className="m-2 justify-between md:hidden" aria-expanded={expanded} aria-controls="settings-navigation" onClick={() => setExpanded(!expanded)}>
        {current}
        <ChevronDown className={cn(expanded && "rotate-180")} />
      </Button>
      <div id="settings-navigation" className={cn("min-h-0 flex-col md:flex", expanded ? "flex" : "hidden")}>
        <div className="relative mx-3 mb-2 md:mt-3">
          <InputGroup>
            <InputGroupAddon><Search aria-hidden /></InputGroupAddon>
            <InputGroupInput
              type="search"
              aria-label={t("filter")}
              placeholder={t("filter")}
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </InputGroup>
        </div>
        <nav className="min-h-0 divide-y overflow-y-auto overscroll-contain px-3 pb-2">
          {groups.length === 0 && <p role="status" className="p-2 text-sm text-muted-foreground">{t("empty")}</p>}
          {groups.map((group) => (
            <div className="py-2 first:pt-1" data-settings-nav-group key={group.id}>
              <div className="mb-1 px-2 text-xs font-semibold tracking-wider text-muted-foreground uppercase" data-settings-nav-group-label>
                {group.label}
              </div>
              {group.items.map(({ id, label, icon: Icon }) => (
                <button
                  key={id}
                  ref={activeTab === id ? selected : undefined}
                  type="button"
                  className="flex min-h-9 w-full items-center gap-2.5 rounded-md px-2 text-left text-sm transition-colors outline-none hover:bg-hover focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset aria-pressed:bg-foreground/10 aria-pressed:font-medium md:min-h-8"
                  aria-pressed={activeTab === id}
                  onClick={() => select(id)}
                >
                  <Icon aria-hidden className={cn("size-4 shrink-0", activeTab !== id && "text-muted-foreground")} />
                  <span data-settings-nav-label>{label}</span>
                </button>
              ))}
            </div>
          ))}
        </nav>
      </div>
    </aside>
  );
}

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
  const activeTab = SETTINGS_NAV_GROUPS
    .flatMap((group) => group.items)
    .find((item) => item.id === requested)?.id ?? lastTab;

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
        <div key={activeTab} className="flex min-h-0 min-w-0 flex-1 flex-col gap-4 overflow-y-auto overscroll-contain p-4 scrollbar-stable md:p-6">
          <SettingsNotices needsSetup={model_profiles.length === 0} pageError={pageError} />

          {activeTab === "appearance" && <AppearanceSettingsSection />}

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

          {activeTab === "prompt-enhancement" && (
            <TaskModelSection
              key="prompt-enhancement"
              id="prompt-enhancement-profile"
              title={msg("settings.promptEnhancement")}
              description={msg("settings.chooseTheModelProfileUsedToImprove")}
              profiles={model_profiles}
              profileId={prompt_enhancement_profile_id}
              onSave={handleSetPromptEnhancementProfile}
            />
          )}

          {activeTab === "titles" && (
            <TitleSettingsSection
              enabled={configData.generate_titles}
              mode={configData.title_mode}
              profiles={model_profiles}
              profileId={configData.title_profile_id}
              onSave={handleSetTitleGeneration}
            />
          )}

          {activeTab === "commit-messages" && (
            <TaskModelSection
              key="commit-messages"
              id="commit-message-profile"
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
          )}

          {activeTab === "prompt-suggestions" && (
            <ToggleModelSection
              id="prompt-suggestions"
              title={msg("settings.promptSuggestions")}
              description={msg("settings.promptSuggestionsDescription")}
              label={msg("settings.suggestNextMessage")}
              toggleDescription={msg("settings.suggestNextMessageCost")}
              modelDescription={msg("settings.suggestNextMessageModel")}
              enabled={suggest_next_prompt}
              profiles={model_profiles}
              profileId={next_prompt_profile_id}
              onSave={handleSetNextPromptSuggestions}
            />
          )}

          {activeTab === "new-sessions" && (
            <NewSessionsSection inWorktree={new_sessions_in_worktree} onSave={handleSetNewSessions} />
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

          {activeTab === "kits" && <KitsSettingsSection />}

          {activeTab === "skills" && <SkillsSettingsSection skills={skills} />}

          {activeTab === "commands" && <CommandsSettingsSection commands={commands} />}

          {activeTab === "agents" && <AgentsSettingsSection agents={agents} />}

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
