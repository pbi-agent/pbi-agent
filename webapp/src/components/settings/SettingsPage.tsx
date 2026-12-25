import { useEffect, useRef } from "react";
import { AlertTriangleIcon, XIcon } from "lucide-react";
import type { ConfigBootstrapPayload, ProviderView } from "../../types";
import { useSettingsConfig } from "./useSettingsConfig";
import { useSettingsDialog, type SettingsTabId } from "../../hooks/useSettingsDialog";
import { cn } from "@/lib/utils";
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
import { PromptEnhancementSettingsSection } from "./PromptEnhancementSettingsSection";
import { ProviderModal } from "./ProviderModal";
import { KitsSettingsSection } from "./KitsSettingsSection";
import { SkillsSettingsSection } from "./SkillsSettingsSection";
import { SpeechSettingsSection } from "./SpeechSettingsSection";

const SETTINGS_NAV_GROUPS: Array<{
  label: string;
  items: Array<{ id: SettingsTabId; label: string; description: string }>;
}> = [
    {
      label: "General",
      items: [
        {
          id: "profile",
          label: "Profile",
          description: "Identity and global instructions",
        },
      ],
    },
    {
      label: "Models",
      items: [
        {
          id: "providers",
          label: "Providers",
          description: "Connections and credentials",
        },
        {
          id: "model-profiles",
          label: "Model Profiles",
          description: "Runtime defaults",
        },
        {
          id: "speech",
          label: "Speech-to-text",
          description: "Dictation provider",
        },
        {
          id: "prompt-enhancement",
          label: "Prompt enhancement",
          description: "Composer model profile",
        },
      ],
    },
    {
      label: "Project",
      items: [
        {
          id: "commands",
          label: "Commands",
          description: "Prompt presets",
        },
        {
          id: "skills",
          label: "Skills",
          description: "Agent capabilities",
        },
        {
          id: "agents",
          label: "Agents",
          description: "Delegated workers",
        },
        {
          id: "kits",
          label: "Kits",
          description: "Workspace setups",
        },
        {
          id: "hooks",
          label: "Hooks",
          description: "Command hook review",
        },
        {
          id: "channels",
          label: "Channels",
          description: "Messaging channels",
        },
      ],
    },
    {
      label: "Desktop",
      items: [
        {
          id: "appearance",
          label: "Appearance",
          description: "Theme and display",
        },
        {
          id: "notifications",
          label: "Notifications",
          description: "Desktop and sound alerts",
        },
        {
          id: "computer",
          label: "Computer use",
          description: "Desktop control limits",
        },
      ],
    },
    {
      label: "Data",
      items: [
        {
          id: "maintenance",
          label: "Maintenance",
          description: "Retention and cleanup",
        },
      ],
    },
  ];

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
          title="Delete Provider"
          body={
            <>
              Delete provider <strong>{modal.provider.name}</strong>? This cannot be
              undone.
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
          title="Delete Profile"
          body={
            <>
              Delete profile <strong>{modal.profile.name}</strong>? This cannot be
              undone.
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
  if (!needsSetup && !pageError) return null;

  return (
    <div className="flex flex-col gap-3">
      {needsSetup && (
        <Alert>
          <AlertDescription>
            Add a provider, sign in if prompted, then create a model profile.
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

export function SettingsPage({ onClose }: { onClose?: () => void }) {
  const { activeTab, setActiveTab } = useSettingsDialog();
  const page = useRef<HTMLElement>(null);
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
    handleSaveMaintenance,
    handleSaveComputer,
    handleSaveUserProfile,
    handleUserProfileDraftChange,
    modalProps,
  } = useSettingsConfig();
  useEffect(() => { page.current?.focus(); }, [configQuery.isLoading]);

  if (!configQuery.data) {
    return (
      <main ref={page} tabIndex={-1} className="flex flex-1 flex-col gap-4 p-5" aria-label="Settings">
        <Button className="self-end" variant="ghost" onClick={onClose}>Close</Button>
        {configQuery.isError ? (
          <Alert variant="destructive">
            <AlertTriangleIcon />
            <AlertDescription>Failed to load settings: {configQuery.error.message}</AlertDescription>
          </Alert>
        ) : (
          <div className="flex flex-1 gap-4" role="status" aria-label="Loading settings">
            <Skeleton className="hidden w-60 md:block" />
            <Skeleton className="h-48 flex-1" />
          </div>
        )}
      </main>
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
    maintenance,
    computer,
    options,
  } = configData;
  const modelCapableProviders = providers.filter((provider) =>
    providerSupportsModelProfiles(provider, configData),
  );

  return (
    <main ref={page} tabIndex={-1} aria-label="Settings" className="flex min-h-0 flex-1 flex-col outline-none">
      <div className="flex min-h-0 flex-1 flex-col md:flex-row">
        <aside
          className="flex min-w-0 shrink-0 flex-col gap-3 border-b md:w-60 border-border bg-muted/40 p-3 md:min-h-0 md:gap-5 md:overflow-hidden md:border-r md:border-b-0 md:px-3 md:py-5"
          aria-label="Settings sections"
        >
          <div className="flex items-center justify-between gap-2 px-2">
            <div className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">
              Settings
            </div>
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              onClick={onClose}
            >
              <XIcon />
              <span className="sr-only">Close</span>
            </Button>
          </div>
          <nav className="flex min-h-0 gap-4 overflow-x-auto md:flex-col md:overflow-y-auto">
            {SETTINGS_NAV_GROUPS.map((group) => (
              <div className="flex shrink-0 flex-col gap-1" data-settings-nav-group key={group.label}>
                <div className="px-2 text-xs font-medium text-muted-foreground" data-settings-nav-group-label>
                  {group.label}
                </div>
                <div className="flex gap-1 md:flex-col">
                  {group.items.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      className={cn(
                        "flex w-max min-w-0 flex-col md:w-full items-start gap-0.5 rounded-md border border-transparent px-3 py-2 text-left text-muted-foreground transition-colors outline-none hover:bg-muted hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50",
                        activeTab === item.id && "border-border bg-muted text-foreground shadow-xs",
                      )}
                      aria-pressed={activeTab === item.id}
                      onClick={() => setActiveTab(item.id)}
                    >
                      <span className="text-sm font-medium whitespace-nowrap" data-settings-nav-label>
                        {item.label}
                      </span>
                      <span className="hidden max-w-full truncate text-xs text-muted-foreground md:block">
                        {item.description}
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </nav>
        </aside>

        <div className="flex min-h-0 min-w-0 flex-1 flex-col gap-4 overflow-y-auto overscroll-contain p-4 md:p-5">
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
            <PromptEnhancementSettingsSection
              profiles={model_profiles}
              profileId={prompt_enhancement_profile_id}
              onSave={handleSetPromptEnhancementProfile}
            />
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
    </main>
  );
}
