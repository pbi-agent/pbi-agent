import { useTranslation } from "react-i18next";
import { useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  AlertCircleIcon,
  FileTextIcon,
  FolderGit2Icon,
  SearchIcon,
} from "lucide-react";
import { ApiError, fetchCommandCandidates, installCommand } from "../../api";
import type {
  CommandCandidateView,
  CommandCandidatesPayload,
  CommandInstallPayload,
  CommandView,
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

function CommandCard({
  command,
  onPreview,
}: {
  command: CommandView;
  onPreview: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  return (
    <SettingsRow
      data-settings-command-card
      title={command.name}
      openLabel={msg("common.preview", { value0: command.name })}
      onOpen={onPreview}
    >
      {command.description ? (
        <p className="text-sm text-muted-foreground">{command.description}</p>
      ) : null}
    </SettingsRow>
  );
}

function CommandPreviewDetails({ command }: { command: CommandView }) {
  const { t: msg } = useTranslation("ui");
  return (
    <div
      className="flex flex-wrap gap-1"
      role="group"
      aria-label={msg("settings.commandMetadata")}
    >
      <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
        {command.slash_alias}
      </span>
      {command.model_profile_id ? (
        <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
          {msg("settings.profile")} {command.model_profile_id}
        </span>
      ) : null}
      <ConfigListSummary label={msg("common.tools")} items={command.allowed_tools} />
      <ConfigListSummary label={msg("settings.skills")} items={command.skills} />
      <ConfigListSummary label={msg("common.subAgents")} items={command.sub_agents} />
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
  candidate: CommandCandidateView;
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
        <div className="text-sm font-medium break-words">{candidate.name}</div>
        <p className="text-sm text-muted-foreground">
          {candidate.description || msg("settings.installNamed", { value0: candidate.slash_alias })}
        </p>
        <div className="flex flex-wrap gap-1">
          <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
            {candidate.slash_alias}
          </span>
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
        kind="command"
        itemName={candidate.name}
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
  listing: CommandCandidatesPayload | null,
): string | null {
  return listing?.source ?? null;
}

export function CommandsSettingsSection({
  commands,
}: {
  commands: CommandView[];
}) {
  const { t: msg } = useTranslation("ui");
  const queryClient = useQueryClient();
  const [previewCommand, setPreviewCommand] = useState<CommandView | null>(
    null,
  );
  const [addOpen, setAddOpen] = useState(false);
  const [customSource, setCustomSource] = useState("");
  const [listing, setListing] = useState<CommandCandidatesPayload | null>(null);
  const [loadingCandidates, setLoadingCandidates] = useState(false);
  const [candidatesError, setCandidatesError] = useState<string | null>(null);
  const [installingCommand, setInstallingCommand] = useState<string | null>(
    null,
  );
  const [installError, setInstallError] = useState<string | null>(null);
  const [conflictRetry, setConflictRetry] = useState<{
    source: string | null;
    name: string;
    commandName: string;
    slashAlias: string;
  } | null>(null);

  function resetDialogState() {
    setCustomSource("");
    setListing(null);
    setLoadingCandidates(false);
    setCandidatesError(null);
    setInstallingCommand(null);
    setInstallError(null);
    setConflictRetry(null);
  }

  async function loadCandidates(source: string | null) {
    setLoadingCandidates(true);
    setCandidatesError(null);
    setInstallError(null);
    setConflictRetry(null);
    try {
      const response = await fetchCommandCandidates(source);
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

  async function applyInstallResponse(response: CommandInstallPayload) {
    queryClient.setQueryData<ConfigBootstrapPayload>(
      ["config-bootstrap"],
      (current) =>
        current
          ? {
              ...current,
              commands: response.commands,
              config_revision: response.config_revision,
            }
          : current,
    );
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["config-bootstrap"] }),
      queryClient.invalidateQueries({ queryKey: ["bootstrap"] }),
    ]);
  }

  async function handleInstall(
    candidate: CommandCandidateView,
    force = false,
    overrideSource?: string | null,
  ) {
    const source = overrideSource ?? candidateInstallSource(listing);
    setInstallingCommand(candidate.command_id);
    setInstallError(null);
    if (!force) setConflictRetry(null);
    try {
      const response = await installCommand({
        source,
        command_name: candidate.command_id,
        ...(force ? { force: true } : {}),
      });
      setListing((current) =>
        markCandidateInstalled(current, (item) => item.command_id === candidate.command_id),
      );
      setConflictRetry(null);
      await applyInstallResponse(response);
    } catch (err) {
      const message = (err as Error).message;
      setInstallError(message);
      if (err instanceof ApiError && err.status === 409) {
        setConflictRetry({
          source,
          name: candidate.name,
          commandName: candidate.command_id,
          slashAlias: candidate.slash_alias,
        });
      } else {
        setConflictRetry(null);
      }
    } finally {
      setInstallingCommand(null);
    }
  }

  function handleBrowseCustomSource(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const source = customSource.trim();
    void loadCandidates(source || null);
  }

  const candidates = listing?.candidates ?? [];
  const sourceLabel = listing?.source ?? msg("settings.officialCatalog");
  const isBusy = loadingCandidates || installingCommand !== null;

  const addButton = (
    <SettingsAddButton empty={commands.length === 0} onClick={openAddDialog}>
      {msg("settings.addCommand")}
    </SettingsAddButton>
  );

  return (
    <SettingsSection>
      <SettingsPanel
        title={msg("settings.projectCommands")}
        description={msg("settings.installedSlashCommandsFromAgentsCommands")}
        actions={commands.length > 0 && addButton}
      >
        {commands.length === 0 ? (
          <EmptyState
            title={msg("settings.noCommandsFound")}
            description={msg("settings.commandsAreSavedPromptsYouRunBy")}
            action={addButton}
          />
        ) : (
          <SettingsList>
            {commands.map((command) => (
              <CommandCard
                key={command.id}
                command={command}
                onPreview={() => setPreviewCommand(command)}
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
            <DialogTitle>{msg("settings.addProjectCommand")}</DialogTitle>
            <DialogDescription>
              {msg("settings.browseTheOfficialCatalogOrEnterA")}
            </DialogDescription>
          </DialogHeader>

          <div className="-m-1 flex min-h-0 flex-col gap-4 overflow-x-hidden overflow-y-auto p-1">
            <form className="flex flex-col" onSubmit={handleBrowseCustomSource}>
              <FieldGroup>
                <Field>
                  <FieldLabel htmlFor="command-source">
                    {msg("settings.customSource")}
                  </FieldLabel>
                  <div className="flex gap-2">
                    <Input
                      id="command-source"
                      className="flex-1"
                      value={customSource}
                      onChange={(event) =>
                        setCustomSource(event.target.value)
                      }
                      placeholder={msg("settings.ownerRepoOrPathToCommands")}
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
                  <div className="text-sm font-medium">
                    {msg("settings.availableCommands")}
                  </div>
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
                  <AlertTitle>{msg("settings.couldNotLoadCommands")}</AlertTitle>
                  <AlertDescription>{candidatesError}</AlertDescription>
                </Alert>
              ) : null}

              {installError ? (
                <Alert variant="destructive">
                  <AlertCircleIcon />
                  <AlertTitle>{msg("settings.couldNotInstallCommand")}</AlertTitle>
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
                                name: conflictRetry.name,
                                command_id: conflictRetry.commandName,
                                slash_alias: conflictRetry.slashAlias,
                                description: "",
                                model_profile_id: null,
                                subpath: null,
                                installed: true,
                              },
                              true,
                              conflictRetry.source,
                            )
                          }
                          disabled={installingCommand !== null}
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
                    title={msg("settings.noCommandsFound")}
                    description={msg("settings.tryAnotherSourceOrBrowseTheOfficial")}
                  />
                ) : (
                  candidates.map((candidate) => (
                    <CandidateCard
                      key={`${sourceLabel}:${candidate.command_id}`}
                      candidate={candidate}
                      isInstalling={
                        installingCommand === candidate.command_id
                      }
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

      {previewCommand ? (
        <SettingsPreviewDialog
          title={previewCommand.name}
          path={previewCommand.path}
          content={previewCommand.instructions}
          icon={FileTextIcon}
          headerContent={<CommandPreviewDetails command={previewCommand} />}
          onClose={() => setPreviewCommand(null)}
        />
      ) : null}
    </SettingsSection>
  );
}
