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
  skill: "Skills",
  command: "Commands",
  agent: "Sub-agents",
  mcp: "MCP servers",
  instructions: "Instructions",
};
const outcomes = { install: "Added", replace: "Overwritten", skip: "Skipped", unsupported: "Skipped (unsupported)" };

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
  const { force, setForce, preview, install, items, conflicts, stale, canApply, done } =
    useKitInstallation(name);

  function status(action: (typeof items)[number]["action"]) {
    if (done) return outcomes[action];
    if (action === "unsupported") return "Unsupported, will skip";
    if (action === "install") return "New";
    return force ? "Conflict, will overwrite" : "Conflict, will skip";
  }
  return (
    <FormDialog
      open
      onOpenChange={(open) => { if (!open && !install.isPending) close(); }}
      title={done ? `Installed ${name}` : `Preview ${name}`}
      description={done ? "Installation summary for this workspace." : "Install into this workspace only. Existing items are kept by default."}
      error={preview.error?.message ?? install.error?.message}
      isPending={install.isPending}
      showCloseButton={!install.isPending}
      onCancel={done ? undefined : close}
      primaryAction={done ? { label: "Done", onClick: close } : preview.isError || stale ? {
        label: stale ? "Refresh preview" : "Retry",
        disabled: preview.isFetching,
        onClick: () => {
          setForce(false);
          install.reset();
          void preview.refetch();
        },
      } : {
        label: "Install kit",
        pendingLabel: "Installing…",
        disabled: !canApply || preview.isFetching,
        onClick: () => { if (preview.data) install.mutate(preview.data.revision); },
      }}
    >
      {preview.isFetching && <div role="status">Loading preview…</div>}
      {preview.isSuccess && !done && !canApply && (
        <p role="status">{conflicts
          ? "All supported items already exist. Enable overwrite to replace them."
          : "This kit contains no supported items to install."}</p>
      )}
      {!done && conflicts && (
        <Field orientation="horizontal">
          <Switch id="kit-force" checked={force} onCheckedChange={setForce} disabled={install.isPending || preview.isFetching || stale} />
          <FieldLabel htmlFor="kit-force">Overwrite conflicting items</FieldLabel>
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
  const catalog = useQuery({ queryKey: ["kits"], queryFn: fetchKits, retry: false });
  return (
    <section className="flex min-h-0 flex-col gap-3 overflow-y-auto">
      <header className="flex flex-col gap-1">
        <div className="text-sm font-medium">Available kits</div>
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          <FolderGit2Icon className="size-3.5 shrink-0" aria-hidden="true" />
          pbi-agent/kits
        </div>
      </header>
      <div className="flex min-w-0 flex-col gap-2" aria-live="polite">
        {catalog.isPending ? (
          <div role="status" className="flex items-center gap-2"><LoadingSpinner /> Loading kits…</div>
        ) : catalog.isError ? (
          <Alert variant="destructive">
            <AlertTitle>Could not load kits</AlertTitle>
            <AlertDescription>
              {catalog.error.message}
              <Button variant="outline" size="sm" onClick={() => void catalog.refetch()}>Retry</Button>
            </AlertDescription>
          </Alert>
        ) : catalog.data.kits.length === 0 ? (
          <EmptyState title="No kits available" description="The official catalog is empty." />
        ) : catalog.data.kits.map((kit) => (
          <div
            key={kit.name}
            className="flex min-w-0 items-start gap-3 rounded-lg border border-border p-3"
            data-candidate-row
          >
            <div className="flex min-w-0 flex-1 flex-col gap-1">
              <div className="text-sm font-medium break-words">{kit.name}</div>
              <p className="text-sm text-muted-foreground">{kit.description || "No description provided."}</p>
            </div>
            <Button
              variant="outline"
              size="sm"
              className="shrink-0"
              aria-label={`Preview ${kit.name}`}
              onClick={() => onPreview(kit.name)}
            >
              <EyeIcon data-icon="inline-start" /> Preview
            </Button>
          </div>
        ))}
      </div>
    </section>
  );
}

export function KitsSettingsSection() {
  const [selected, setSelected] = useState<string | null>(null);
  const [addOpen, setAddOpen] = useState(false);
  return (
    <SettingsSection>
      <SettingsPanel
        title="Project Kits"
        description="Add a collection of skills, commands, sub-agents, MCP servers, and instructions to this workspace."
        actions={
          <Button type="button" variant="ghost" size="sm" onClick={() => setAddOpen(true)}>
            <PlusIcon data-icon="inline-start" />
            Add Kit
          </Button>
        }
      >
        <EmptyState
          title="Manage installed items individually"
          description="After installing a kit, find its items in their respective settings sections."
        />
      </SettingsPanel>
      {selected ? <KitDialog name={selected} close={() => setSelected(null)} /> : (
      <Dialog open={addOpen} onOpenChange={setAddOpen}>
        <DialogContent className="flex max-h-dvh flex-col overflow-hidden sm:max-w-2xl">
          <DialogHeader className="shrink-0">
            <DialogTitle>Add Project Kit</DialogTitle>
            <DialogDescription>
              Browse the official catalog and preview changes before installing a kit.
            </DialogDescription>
          </DialogHeader>
          <KitCatalog onPreview={setSelected} />
        </DialogContent>
      </Dialog>
      )}
    </SettingsSection>
  );
}
