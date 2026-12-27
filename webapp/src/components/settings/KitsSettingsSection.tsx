import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { EyeIcon, FolderGit2Icon, PlusIcon } from "lucide-react";
import { ApiError, fetchKits, installKit } from "../../api";
import { EmptyState } from "../shared/EmptyState";
import { LoadingSpinner } from "../shared/LoadingSpinner";
import { Alert, AlertDescription, AlertTitle } from "../ui/alert";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "../ui/dialog";
import { Field, FieldLabel } from "../ui/field";
import { FormDialog } from "../ui/form-dialog";
import { Switch } from "../ui/switch";
import { SettingsPanel, SettingsSection } from "./settings-layout";

const groups = {
  get skill() { return msg("settings.skills"); },
  get command() { return msg("settings.commands"); },
  get agent() { return msg("common.subAgents"); },
  get mcp() { return msg("settings.mcpServers"); },
  instructions: "Instructions",
};
const outcomes = { get install() { return msg("common.added"); }, get replace() { return msg("settings.overwritten"); }, get skip() { return msg("settings.skippedItem"); }, get unsupported() { return msg("settings.skippedUnsupported"); } };

function useKitInstallation(name: string) {
  const [force, setForce] = useState(false);
  const client = useQueryClient();
  const preview = useQuery({
    queryKey: ["kit-preview", name],
    queryFn: () => installKit({ kit_name: name, dry_run: true }),
    retry: false,
    gcTime: 0,
    staleTime: Infinity,
  });
  const install = useMutation({
    mutationFn: (revision: string) => installKit({ kit_name: name, dry_run: false, force, revision }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["config-bootstrap"] });
      void client.invalidateQueries({ queryKey: ["bootstrap"] });
    },
  });
  const items = install.data?.items ?? preview.data?.items ?? [];
  const conflicts = items.some((item) => item.action === "skip");
  const stale = install.error instanceof ApiError && install.error.status === 409;
  const canApply = items.some((item) => item.action === "install") || (conflicts && force);
  const done = install.data?.applied;
  return { force, setForce, preview, install, items, conflicts, stale, canApply, done };
}

function KitDialog({ name, close }: { name: string; close: () => void }) {
  const { t: msg } = useTranslation("ui");
  const { force, setForce, preview, install, items, conflicts, stale, canApply, done } =
    useKitInstallation(name);

  function status(action: (typeof items)[number]["action"]) {
    if (done) return outcomes[action];
    if (action === "unsupported") return msg("settings.unsupportedWillSkip");
    if (action === "install") return msg("settings.newItem");
    return force ? msg("settings.conflictWillOverwrite") : msg("settings.conflictWillSkip");
  }
  return (
    <FormDialog
      open
      onOpenChange={(open) => { if (!open && !install.isPending) close(); }}
      title={done ? msg("settings.kitInstalled", { value0: name }) : msg("common.preview", { value0: name })}
      description={done ? msg("settings.installationSummaryForThisWorkspace") : msg("settings.installIntoThisWorkspaceOnlyExistingItems")}
      error={preview.error?.message ?? install.error?.message}
      isPending={install.isPending}
      showCloseButton={!install.isPending}
      onCancel={done ? undefined : close}
      primaryAction={done ? { label: msg("common.done"), onClick: close } : preview.isError || stale ? {
        label: stale ? msg("settings.refreshPreview") : msg("common.retry"),
        disabled: preview.isFetching,
        onClick: () => {
          setForce(false);
          install.reset();
          void preview.refetch();
        },
      } : {
        label: msg("settings.installKit"),
        pendingLabel: msg("settings.installing"),
        disabled: !canApply || preview.isFetching,
        onClick: () => { if (preview.data) install.mutate(preview.data.revision); },
      }}
    >
      {preview.isFetching && <div role="status">{msg("settings.loadingPreview")}</div>}
      {preview.isSuccess && !done && !canApply && (
        <p role="status">{conflicts
          ? msg("settings.allSupportedItemsAlreadyExistEnableOverwrite")
          : msg("settings.thisKitContainsNoSupportedItemsTo")}</p>
      )}
      {!done && conflicts && (
        <Field orientation="horizontal">
          <Switch id="kit-force" checked={force} onCheckedChange={setForce} disabled={install.isPending || preview.isFetching || stale} />
          <FieldLabel htmlFor="kit-force">{msg("settings.overwriteConflictingItems")}</FieldLabel>
        </Field>
      )}
      {Object.entries(groups).map(([kind, title]) => {
        const entries = items.filter((item) => item.kind === kind);
        if (!entries.length) return null;
        return (
          <section key={kind} className="flex flex-col gap-2">
            <h3 className="text-sm font-medium">{title}</h3>
            {entries.map((item) => (
              <div key={item.name} className="flex items-center justify-between gap-2 text-sm">
                <span className="min-w-0 break-all">{item.name}</span>
                <Badge variant={item.action === "install" ? "secondary" : "outline"}>
                  {status(item.action)}
                </Badge>
              </div>
            ))}
          </section>
        );
      })}
    </FormDialog>
  );
}

function KitCatalog({ onPreview }: { onPreview: (name: string) => void }) {
  const { t: msg } = useTranslation("ui");
  const catalog = useQuery({ queryKey: ["kits"], queryFn: fetchKits, retry: false });
  return (
    <section className="flex min-h-0 flex-col gap-3 overflow-y-auto">
      <header className="flex flex-col gap-1">
        <div className="text-sm font-medium">{msg("settings.availableKits")}</div>
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          <FolderGit2Icon className="size-3.5 shrink-0" aria-hidden="true" />
          pbi-agent/kits
        </div>
      </header>
      <div className="flex min-w-0 flex-col gap-2" aria-live="polite">
        {catalog.isPending ? (
          <div role="status" className="flex items-center gap-2"><LoadingSpinner /> {msg("settings.loadingKits")}</div>
        ) : catalog.isError ? (
          <Alert variant="destructive">
            <AlertTitle>{msg("settings.couldNotLoadKits")}</AlertTitle>
            <AlertDescription>
              {catalog.error.message}
              <Button variant="outline" size="sm" onClick={() => void catalog.refetch()}>{msg("common.retry")}</Button>
            </AlertDescription>
          </Alert>
        ) : catalog.data.kits.length === 0 ? (
          <EmptyState title={msg("settings.noKitsAvailable")} description={msg("settings.theOfficialCatalogIsEmpty")} />
        ) : catalog.data.kits.map((kit) => (
          <div
            key={kit.name}
            className="flex min-w-0 items-start gap-3 rounded-lg border border-border p-3"
            data-candidate-row
          >
            <div className="flex min-w-0 flex-1 flex-col gap-1">
              <div className="text-sm font-medium break-words">{kit.name}</div>
              <p className="text-sm text-muted-foreground">{kit.description || msg("settings.noDescriptionProvided")}</p>
            </div>
            <Button
              variant="outline"
              size="sm"
              className="shrink-0"
              aria-label={msg("common.preview", { value0: kit.name })}
              onClick={() => onPreview(kit.name)}
            >
              <EyeIcon data-icon="inline-start" /> {msg("common.previewAction")}
            </Button>
          </div>
        ))}
      </div>
    </section>
  );
}

export function KitsSettingsSection() {
  const { t: msg } = useTranslation("ui");
  const [selected, setSelected] = useState<string | null>(null);
  const [addOpen, setAddOpen] = useState(false);
  return (
    <SettingsSection>
      <SettingsPanel
        title={msg("settings.projectKits")}
        description={msg("settings.addACollectionOfSkillsCommandsSub")}
        actions={
          <Button type="button" variant="ghost" size="sm" onClick={() => setAddOpen(true)}>
            <PlusIcon data-icon="inline-start" />
            {msg("settings.addKit")}
          </Button>
        }
      />
      {selected ? <KitDialog name={selected} close={() => setSelected(null)} /> : (
      <Dialog open={addOpen} onOpenChange={setAddOpen}>
        <DialogContent className="flex max-h-dvh flex-col overflow-hidden sm:max-w-2xl">
          <DialogHeader className="shrink-0">
            <DialogTitle>{msg("settings.addProjectKit")}</DialogTitle>
            <DialogDescription>
              {msg("settings.browseTheOfficialCatalogAndPreviewChanges")}
            </DialogDescription>
          </DialogHeader>
          <KitCatalog onPreview={setSelected} />
        </DialogContent>
      </Dialog>
      )}
    </SettingsSection>
  );
}
