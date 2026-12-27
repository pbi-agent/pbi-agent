import { useTranslation } from "react-i18next";
import { useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  AlertCircleIcon,
  FolderGit2Icon,
  SearchIcon,
  BotIcon,
} from "lucide-react";
import {
  ApiError,
  fetchAgentCandidates,
  installAgent,
  setAgentEnabled,
  setAllAgentsEnabled,
} from "../../api";
import type {
  AgentCandidateView,
  AgentCandidatesPayload,
  AgentInstallPayload,
  AgentView,
  ConfigBootstrapPayload,
} from "../../types";
import { EmptyState } from "../shared/EmptyState";
import { LoadingSpinner } from "../shared/LoadingSpinner";
import {
  CandidateInstallActions,
  markCandidateInstalled,
} from "./CandidateInstallActions";
import { SettingsPreviewDialog } from "./SettingsPreviewDialog";
import { Alert, AlertDescription, AlertTitle } from "../ui/alert";
import { Button } from "../ui/button";
import { SettingsAddButton, SettingsList, SettingsPanel, SettingsRow, SettingsSection } from "./settings-layout";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "../ui/dialog";
import { Field, FieldGroup, FieldLabel } from "../ui/field";
import { Input } from "../ui/input";
import { Separator } from "../ui/separator";
import { Skeleton } from "../ui/skeleton";
import { Switch } from "../ui/switch";

function ConfigListSummary({
  label,
  items,
}: {
  label: string;
  items: string[] | null;
}) {
  const { t: msg } = useTranslation("ui");
  if (!items?.length) return null;
  return (
    <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
      {msg("common.labelled", { label, value: items.join(", ") })}
    </span>
  );
}

function AgentCard({
  agent,
  onPreview,
  onToggle,
  toggling,
}: {
  agent: AgentView;
  onPreview: () => void;
  onToggle: (enabled: boolean) => void;
  toggling: boolean;
}) {
  const { t: msg } = useTranslation("ui");
  return (
    <SettingsRow
      data-settings-item-card
      title={agent.name}
      openLabel={msg("common.preview", { value0: agent.name })}
      onOpen={onPreview}
      actions={
        <Switch
          size="sm"
          checked={agent.enabled !== false}
          disabled={toggling}
          onCheckedChange={onToggle}
          aria-label={`${agent.enabled !== false ? msg("settings.disable") : msg("settings.enable")} ${agent.name}`}
        />
      }
    >
      {agent.description ? (
        <p className="text-sm text-muted-foreground">{agent.description}</p>
      ) : null}
    </SettingsRow>
  );
}

function AgentPreviewDetails({ agent }: { agent: AgentView }) {
  const { t: msg } = useTranslation("ui");
  const hasDetails =
    agent.enabled === false ||
    Boolean(agent.model_profile_id) ||
    Boolean(agent.allowed_tools?.length) ||
    Boolean(agent.skills?.length) ||
    Boolean(agent.commands?.length) ||
    Boolean(agent.sub_agents?.length);

  if (!hasDetails) return null;

  return (
    <div
      className="flex flex-wrap gap-1"
      role="group"
      aria-label={msg("settings.agentMetadata")}
    >
      {agent.enabled === false ? (
        <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
          {msg("settings.disabled")}
        </span>
      ) : null}
      {agent.model_profile_id ? (
        <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
          {msg("settings.profile")} {agent.model_profile_id}
        </span>
      ) : null}
      <ConfigListSummary label={msg("common.tools")} items={agent.allowed_tools} />
      <ConfigListSummary label={msg("settings.skills")} items={agent.skills} />
      <ConfigListSummary label={msg("settings.commands")} items={agent.commands} />
      <ConfigListSummary label={msg("common.subAgents")} items={agent.sub_agents} />
    </div>
  );
}

function CandidateSkeleton() {
  return (
    <div className="flex min-w-0 items-start gap-3 rounded-lg border border-border p-3">
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <Skeleton className="h-4 w-40" />
        <Skeleton className="h-3 w-full" />
        <Skeleton className="h-3 w-24" />
      </div>
      <Skeleton className="h-8 w-20 shrink-0" />
    </div>
  );
}

function CandidateCard({
  candidate,
  isInstalling,
  isInstalled,
  disabled,
  onInstall,
  onReplace,
}: {
  candidate: AgentCandidateView;
  isInstalling: boolean;
  isInstalled: boolean;
  disabled: boolean;
  onInstall: () => void;
  onReplace: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  return (
    <div
      className="flex min-w-0 flex-col items-start gap-3 rounded-lg border border-border p-3 sm:flex-row"
      data-candidate-row
    >
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="text-sm font-medium break-words">
          {candidate.agent_name}
        </div>
        <p className="text-sm text-muted-foreground">
          {candidate.description || msg("settings.noDescriptionProvided")}
        </p>
        <div className="flex flex-wrap gap-1">
          {candidate.model_profile_id ? (
            <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
              {msg("settings.profile")} {candidate.model_profile_id}
            </span>
          ) : null}
          {candidate.subpath ? (
            <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
              {candidate.subpath}
            </span>
          ) : null}
        </div>
      </div>
      <CandidateInstallActions
        kind="agent"
        itemName={candidate.agent_name}
        isInstalling={isInstalling}
        isInstalled={isInstalled}
        disabled={disabled}
        onInstall={onInstall}
        onReplace={onReplace}
      />
    </div>
  );
}

function candidateInstallSource(
  listing: AgentCandidatesPayload | null,
): string | null {
  return listing?.source ?? null;
}

export function AgentsSettingsSection({ agents }: { agents: AgentView[] }) {
  const { t: msg } = useTranslation("ui");
  const queryClient = useQueryClient();
  const [previewAgent, setPreviewAgent] = useState<AgentView | null>(null);
  const [addOpen, setAddOpen] = useState(false);
  const [customSource, setCustomSource] = useState("");
  const [listing, setListing] = useState<AgentCandidatesPayload | null>(null);
  const [loadingCandidates, setLoadingCandidates] = useState(false);
  const [candidatesError, setCandidatesError] = useState<string | null>(null);
  const [installingAgent, setInstallingAgent] = useState<string | null>(null);
  const [togglingAgent, setTogglingAgent] = useState<string | null>(null);
  const [togglingAll, setTogglingAll] = useState(false);
  const [installError, setInstallError] = useState<string | null>(null);
  const [conflictRetry, setConflictRetry] = useState<{
    source: string | null;
    agentName: string;
  } | null>(null);

  function resetDialogState() {
    setCustomSource("");
    setListing(null);
    setLoadingCandidates(false);
    setCandidatesError(null);
    setInstallingAgent(null);
    setInstallError(null);
    setConflictRetry(null);
  }

  async function loadCandidates(source: string | null) {
    setLoadingCandidates(true);
    setCandidatesError(null);
    setInstallError(null);
    setConflictRetry(null);
    try {
      const response = await fetchAgentCandidates(source);
      setListing(response);
    } catch (err) {
      setListing(null);
      setCandidatesError((err as Error).message);
    } finally {
      setLoadingCandidates(false);
    }
  }

  function openAddDialog() {
    resetDialogState();
    setAddOpen(true);
    void loadCandidates(null);
  }

  function closeAddDialog() {
    setAddOpen(false);
    resetDialogState();
  }

  async function applyInstallResponse(response: AgentInstallPayload) {
    queryClient.setQueryData<ConfigBootstrapPayload>(
      ["config-bootstrap"],
      (current) =>
        current
          ? {
              ...current,
              agents: response.agents,
              config_revision: response.config_revision,
            }
          : current,
    );
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["config-bootstrap"] }),
      queryClient.invalidateQueries({ queryKey: ["bootstrap"] }),
    ]);
  }

  async function applyAgentListResponse(response: {
    agents: AgentView[];
    config_revision: string;
  }) {
    queryClient.setQueryData<ConfigBootstrapPayload>(
      ["config-bootstrap"],
      (current) =>
        current
          ? {
              ...current,
              agents: response.agents,
              config_revision: response.config_revision,
            }
          : current,
    );
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["config-bootstrap"] }),
      queryClient.invalidateQueries({ queryKey: ["bootstrap"] }),
    ]);
  }

  async function handleToggleAgent(agent: AgentView, enabled: boolean) {
    setTogglingAgent(agent.name);
    try {
      const response = await setAgentEnabled(agent.name, enabled);
      await applyAgentListResponse(response);
    } catch {
      // Keep the tab free of notification cards.
    } finally {
      setTogglingAgent(null);
    }
  }

  async function handleToggleAll(enabled: boolean) {
    setTogglingAll(true);
    try {
      const response = await setAllAgentsEnabled(enabled);
      await applyAgentListResponse(response);
    } catch {
      // Keep the tab free of notification cards.
    } finally {
      setTogglingAll(false);
    }
  }

  async function handleInstall(
    candidate: AgentCandidateView,
    force = false,
    overrideSource?: string | null,
  ) {
    const source = overrideSource ?? candidateInstallSource(listing);
    setInstallingAgent(candidate.agent_name);
    setInstallError(null);
    if (!force) setConflictRetry(null);
    try {
      const response = await installAgent({
        source,
        agent_name: candidate.agent_name,
        ...(force ? { force: true } : {}),
      });
      setListing((current) =>
        markCandidateInstalled(current, (item) => item.agent_name === candidate.agent_name),
      );
      setConflictRetry(null);
      await applyInstallResponse(response);
    } catch (err) {
      const message = (err as Error).message;
      setInstallError(message);
      if (err instanceof ApiError && err.status === 409) {
        setConflictRetry({ source, agentName: candidate.agent_name });
      } else {
        setConflictRetry(null);
      }
    } finally {
      setInstallingAgent(null);
    }
  }

  function handleBrowseCustomSource(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const source = customSource.trim();
    void loadCandidates(source || null);
  }

  const candidates = listing?.candidates ?? [];
  const sourceLabel = listing?.source ?? msg("settings.officialCatalog");
  const isBusy = loadingCandidates || installingAgent !== null;

  const addButton = (
    <SettingsAddButton empty={agents.length === 0} onClick={openAddDialog}>
      {msg("settings.addAgent")}
    </SettingsAddButton>
  );

  return (
    <SettingsSection>
      <SettingsPanel
        title={msg("settings.projectAgents")}
        description={msg("settings.installedSubAgentsFromAgentsAgents")}
        actions={
          <>
            {agents.length > 0 ? (
              <div
                className="flex items-center gap-1"
                role="group"
                aria-label={msg("settings.toggleAllAgents")}
              >
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => void handleToggleAll(true)}
                  disabled={togglingAll}
                >
                  {msg("settings.enableAll")}
                </Button>
                <Separator orientation="vertical" className="h-4" />
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => void handleToggleAll(false)}
                  disabled={togglingAll}
                >
                  {msg("settings.disableAll")}
                </Button>
              </div>
            ) : null}
            {agents.length > 0 && addButton}
          </>
        }
      >
        {agents.length === 0 ? (
          <EmptyState
            title={msg("settings.noProjectAgentsInstalled")}
            description={msg("settings.theMainAgentCanHandTasksTo")}
            action={addButton}
          />
        ) : (
          <SettingsList>
            {agents.map((agent) => (
              <AgentCard
                key={agent.id}
                agent={agent}
                onPreview={() => setPreviewAgent(agent)}
                onToggle={(enabled) => void handleToggleAgent(agent, enabled)}
                toggling={togglingAgent === agent.name}
              />
            ))}
          </SettingsList>
        )}
      </SettingsPanel>

      <Dialog
        open={addOpen}
        onOpenChange={(nextOpen) => {
          if (!nextOpen) closeAddDialog();
        }}
      >
        <DialogContent className="flex max-h-dvh flex-col overflow-hidden sm:max-w-2xl">
          <DialogHeader className="shrink-0">
            <DialogTitle>{msg("settings.addProjectAgent")}</DialogTitle>
            <DialogDescription>
              {msg("settings.browseTheOfficialCatalogOrEnterA")}
            </DialogDescription>
          </DialogHeader>

          <div className="-m-1 flex min-h-0 flex-col gap-4 overflow-x-hidden overflow-y-auto p-1">
            <form
              className="flex flex-col"
              onSubmit={handleBrowseCustomSource}
            >
              <FieldGroup>
                <Field>
                  <FieldLabel htmlFor="agent-source">
                    {msg("settings.customSource")}
                  </FieldLabel>
                  <div className="flex gap-2">
                    <Input
                      id="agent-source"
                      className="flex-1"
                      value={customSource}
                      onChange={(event) =>
                        setCustomSource(event.target.value)
                      }
                      placeholder={msg("settings.ownerRepoOrPathToAgents")}
                      disabled={isBusy}
                    />
                    <Button
                      type="submit"
                      variant="outline"
                      disabled={isBusy}
                    >
                      {loadingCandidates ? (
                        <LoadingSpinner size="sm" />
                      ) : (
                        <SearchIcon data-icon="inline-start" />
                      )}
                      {msg("settings.browse")}
                    </Button>
                  </div>
                </Field>
              </FieldGroup>
            </form>

            <Separator />

            <section className="flex min-w-0 flex-col gap-3">
              <header className="flex items-start justify-between gap-2">
                <div className="flex min-w-0 flex-col gap-1">
                  <div className="text-sm font-medium">{msg("settings.availableAgents")}</div>
                  <div className="flex min-w-0 items-center gap-2 text-xs text-muted-foreground">
                    <FolderGit2Icon
                      className="size-3.5 shrink-0"
                      aria-hidden="true"
                    />
                    <span className="min-w-0 truncate">{sourceLabel}</span>
                    {listing?.ref ? (
                      <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
                        {listing.ref}
                      </span>
                    ) : null}
                  </div>
                </div>
              </header>

              {candidatesError ? (
                <Alert variant="destructive">
                  <AlertCircleIcon />
                  <AlertTitle>{msg("settings.couldNotLoadAgents")}</AlertTitle>
                  <AlertDescription>{candidatesError}</AlertDescription>
                </Alert>
              ) : null}

              {installError ? (
                <Alert variant="destructive">
                  <AlertCircleIcon />
                  <AlertTitle>{msg("settings.couldNotInstallAgent")}</AlertTitle>
                  <AlertDescription>
                    <div className="flex flex-col items-start gap-2">
                      <span>{installError}</span>
                      {conflictRetry ? (
                        <Button
                          type="button"
                          variant="destructive"
                          size="sm"
                          onClick={() =>
                            void handleInstall(
                              {
                                agent_name: conflictRetry.agentName,
                                description: "",
                                model_profile_id: null,
                                subpath: null,
                                installed: true,
                              },
                              true,
                              conflictRetry.source,
                            )
                          }
                          disabled={installingAgent !== null}
                        >
                          {msg("settings.replaceExisting")}
                        </Button>
                      ) : null}
                    </div>
                  </AlertDescription>
                </Alert>
              ) : null}

              <div className="flex min-w-0 flex-col gap-2" aria-live="polite">
                {loadingCandidates ? (
                  <>
                    <CandidateSkeleton />
                    <CandidateSkeleton />
                    <CandidateSkeleton />
                  </>
                ) : candidates.length === 0 && !candidatesError ? (
                  <EmptyState
                    title={msg("settings.noAgentsFound")}
                    description={msg("settings.tryAnotherSourceOrBrowseTheOfficial")}
                  />
                ) : (
                  candidates.map((candidate) => (
                    <CandidateCard
                      key={`${sourceLabel}:${candidate.agent_name}`}
                      candidate={candidate}
                      isInstalling={installingAgent === candidate.agent_name}
                      isInstalled={candidate.installed}
                      disabled={isBusy}
                      onInstall={() => void handleInstall(candidate)}
                      onReplace={() => void handleInstall(candidate, true)}
                    />
                  ))
                )}
              </div>
            </section>
          </div>
        </DialogContent>
      </Dialog>

      {previewAgent ? (
        <SettingsPreviewDialog
          title={previewAgent.name}
          path={previewAgent.path}
          content={previewAgent.instructions}
          icon={BotIcon}
          headerContent={<AgentPreviewDetails agent={previewAgent} />}
          onClose={() => setPreviewAgent(null)}
        />
      ) : null}
    </SettingsSection>
  );
}
