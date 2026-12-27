import { useTranslation } from "react-i18next";
import { useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  AlertCircleIcon,
  FolderGit2Icon,
  SearchIcon,
  BookOpenIcon,
} from "lucide-react";
import {
  ApiError,
  fetchSkillCandidates,
  installSkill,
  setAllSkillsEnabled,
  setSkillEnabled,
} from "../../api";
import type {
  ConfigBootstrapPayload,
  SkillCandidateView,
  SkillCandidatesPayload,
  SkillInstallPayload,
  SkillView,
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

function SkillCard({
  skill,
  onPreview,
  onToggle,
  toggling,
}: {
  skill: SkillView;
  onPreview: () => void;
  onToggle: (enabled: boolean) => void;
  toggling: boolean;
}) {
  const { t: msg } = useTranslation("ui");
  return (
    <SettingsRow
      data-settings-item-card
      title={skill.name}
      openLabel={msg("common.preview", { value0: skill.name })}
      onOpen={onPreview}
      actions={
        <Switch
          size="sm"
          checked={skill.enabled !== false}
          disabled={toggling}
          onCheckedChange={onToggle}
          aria-label={`${skill.enabled !== false ? msg("settings.disable") : msg("settings.enable")} ${skill.name}`}
        />
      }
    >
      {skill.description ? (
        <p className="text-sm text-muted-foreground">{skill.description}</p>
      ) : null}
    </SettingsRow>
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
  candidate: SkillCandidateView;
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
          {candidate.description || msg("settings.noDescriptionProvided")}
        </p>
        {candidate.subpath ? (
          <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
            {candidate.subpath}
          </span>
        ) : null}
      </div>
      <CandidateInstallActions
        kind="skill"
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
  listing: SkillCandidatesPayload | null,
): string | null {
  return listing?.source ?? null;
}

export function SkillsSettingsSection({ skills }: { skills: SkillView[] }) {
  const { t: msg } = useTranslation("ui");
  const queryClient = useQueryClient();
  const [previewSkill, setPreviewSkill] = useState<SkillView | null>(null);
  const [addOpen, setAddOpen] = useState(false);
  const [customSource, setCustomSource] = useState("");
  const [listing, setListing] = useState<SkillCandidatesPayload | null>(null);
  const [loadingCandidates, setLoadingCandidates] = useState(false);
  const [candidatesError, setCandidatesError] = useState<string | null>(null);
  const [installingSkill, setInstallingSkill] = useState<string | null>(null);
  const [installError, setInstallError] = useState<string | null>(null);
  const [conflictRetry, setConflictRetry] = useState<{
    source: string | null;
    skillName: string;
  } | null>(null);
  const [togglingSkill, setTogglingSkill] = useState<string | null>(null);
  const [togglingAll, setTogglingAll] = useState(false);

  function resetDialogState() {
    setCustomSource("");
    setListing(null);
    setLoadingCandidates(false);
    setCandidatesError(null);
    setInstallingSkill(null);
    setInstallError(null);
    setConflictRetry(null);
  }

  async function loadCandidates(source: string | null) {
    setLoadingCandidates(true);
    setCandidatesError(null);
    setInstallError(null);
    setConflictRetry(null);
    try {
      const response = await fetchSkillCandidates(source);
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

  async function applyInstallResponse(response: SkillInstallPayload) {
    queryClient.setQueryData<ConfigBootstrapPayload>(
      ["config-bootstrap"],
      (current) =>
        current
          ? {
              ...current,
              skills: response.skills,
              config_revision: response.config_revision,
            }
          : current,
    );
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["config-bootstrap"] }),
      queryClient.invalidateQueries({ queryKey: ["bootstrap"] }),
    ]);
  }

  async function applySkillListResponse(response: {
    skills: SkillView[];
    config_revision: string;
  }) {
    queryClient.setQueryData<ConfigBootstrapPayload>(
      ["config-bootstrap"],
      (current) =>
        current
          ? {
              ...current,
              skills: response.skills,
              config_revision: response.config_revision,
            }
          : current,
    );
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["config-bootstrap"] }),
      queryClient.invalidateQueries({ queryKey: ["bootstrap"] }),
    ]);
  }

  async function handleToggleSkill(skill: SkillView, enabled: boolean) {
    setTogglingSkill(skill.name);
    try {
      const response = await setSkillEnabled(skill.name, enabled);
      await applySkillListResponse(response);
    } catch {
      // Keep the tab free of notification cards.
    } finally {
      setTogglingSkill(null);
    }
  }

  async function handleToggleAll(enabled: boolean) {
    setTogglingAll(true);
    try {
      const response = await setAllSkillsEnabled(enabled);
      await applySkillListResponse(response);
    } catch {
      // Keep the tab free of notification cards.
    } finally {
      setTogglingAll(false);
    }
  }

  async function handleInstall(
    candidate: SkillCandidateView,
    force = false,
    overrideSource?: string | null,
  ) {
    const source = overrideSource ?? candidateInstallSource(listing);
    setInstallingSkill(candidate.name);
    setInstallError(null);
    if (!force) setConflictRetry(null);
    try {
      const response = await installSkill({
        source,
        skill_name: candidate.name,
        ...(force ? { force: true } : {}),
      });
      setListing((current) =>
        markCandidateInstalled(current, (item) => item.name === candidate.name),
      );
      setConflictRetry(null);
      await applyInstallResponse(response);
    } catch (err) {
      const message = (err as Error).message;
      setInstallError(message);
      if (err instanceof ApiError && err.status === 409) {
        setConflictRetry({ source, skillName: candidate.name });
      } else {
        setConflictRetry(null);
      }
    } finally {
      setInstallingSkill(null);
    }
  }

  function handleBrowseCustomSource(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const source = customSource.trim();
    void loadCandidates(source || null);
  }

  const candidates = listing?.candidates ?? [];
  const sourceLabel = listing?.source ?? msg("settings.officialCatalog");
  const isBusy = loadingCandidates || installingSkill !== null;

  const addButton = (
    <SettingsAddButton empty={skills.length === 0} onClick={openAddDialog}>
      {msg("settings.addSkill")}
    </SettingsAddButton>
  );

  return (
    <SettingsSection>
      <SettingsPanel
        title={msg("settings.projectSkills")}
        description={msg("settings.installedAgentSkillsFromAgentsSkills")}
        actions={
          <>
            {skills.length > 0 ? (
              <div
                className="flex items-center gap-1"
                role="group"
                aria-label={msg("settings.toggleAllSkills")}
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
            {skills.length > 0 && addButton}
          </>
        }
      >
        {skills.length === 0 ? (
          <EmptyState
            title={msg("settings.noProjectSkillsInstalled")}
            description={msg("settings.skillsGiveTheAgentInstructionsForSpecific")}
            action={addButton}
          />
        ) : (
          <SettingsList>
            {skills.map((skill) => (
              <SkillCard
                key={skill.id}
                skill={skill}
                onPreview={() => setPreviewSkill(skill)}
                onToggle={(enabled) => void handleToggleSkill(skill, enabled)}
                toggling={togglingSkill === skill.name}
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
            <DialogTitle>{msg("settings.addProjectSkill")}</DialogTitle>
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
                  <FieldLabel htmlFor="skill-source">
                    {msg("settings.customSource")}
                  </FieldLabel>
                  <div className="flex gap-2">
                    <Input
                      id="skill-source"
                      className="flex-1"
                      value={customSource}
                      onChange={(event) =>
                        setCustomSource(event.target.value)
                      }
                      placeholder={msg("settings.ownerRepoOrPathToSkills")}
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
                  <div className="text-sm font-medium">{msg("settings.availableSkills")}</div>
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
                  <AlertTitle>{msg("settings.couldNotLoadSkills")}</AlertTitle>
                  <AlertDescription>{candidatesError}</AlertDescription>
                </Alert>
              ) : null}

              {installError ? (
                <Alert variant="destructive">
                  <AlertCircleIcon />
                  <AlertTitle>{msg("settings.couldNotInstallSkill")}</AlertTitle>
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
                                name: conflictRetry.skillName,
                                description: "",
                                subpath: null,
                                installed: true,
                              },
                              true,
                              conflictRetry.source,
                            )
                          }
                          disabled={installingSkill !== null}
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
                    title={msg("settings.noSkillsFound")}
                    description={msg("settings.tryAnotherSourceOrBrowseTheOfficial")}
                  />
                ) : (
                  candidates.map((candidate) => (
                    <CandidateCard
                      key={`${sourceLabel}:${candidate.name}`}
                      candidate={candidate}
                      isInstalling={installingSkill === candidate.name}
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

      {previewSkill ? (
        <SettingsPreviewDialog
          title={previewSkill.name}
          path={previewSkill.path}
          content={previewSkill.instructions}
          icon={BookOpenIcon}
          onClose={() => setPreviewSkill(null)}
        />
      ) : null}
    </SettingsSection>
  );
}
