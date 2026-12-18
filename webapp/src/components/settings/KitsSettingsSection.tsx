import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { EyeIcon } from "lucide-react";
import { ApiError, fetchKits, installKit } from "../../api";
import { EmptyState } from "../shared/EmptyState";
import { LoadingSpinner } from "../shared/LoadingSpinner";
import { Alert, AlertDescription, AlertTitle } from "../ui/alert";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { Card, CardDescription, CardFooter, CardHeader, CardTitle } from "../ui/card";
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
const outcomes = { install: "Added", replace: "Overwritten", skip: "Skipped", unsupported: "Skipped · Unsupported" };

function KitDialog({ name, close }: { name: string; close: () => void }) {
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
  function status(action: (typeof items)[number]["action"]) {
    if (done) return outcomes[action];
    if (action === "unsupported") return "Unsupported · Skip";
    if (action === "install") return "New";
    return force ? "Conflict · Overwrite" : "Conflict · Skip";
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

export function KitsSettingsSection() {
  const [selected, setSelected] = useState<string | null>(null);
  const catalog = useQuery({ queryKey: ["kits"], queryFn: fetchKits, retry: false });
  return (
    <SettingsSection>
      <SettingsPanel title="Project Kits" description="Preview and install workspace setups from pbi-agent/kits.">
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
          <Card size="sm" data-settings-item-card key={kit.name}>
            <CardHeader>
              <CardTitle>{kit.name}</CardTitle>
              <CardDescription>{kit.description}</CardDescription>
            </CardHeader>
            <CardFooter className="justify-end">
              <Button variant="outline" size="sm" aria-label={`Preview ${kit.name}`} onClick={() => setSelected(kit.name)}>
                <EyeIcon data-icon="inline-start" /> Preview
              </Button>
            </CardFooter>
          </Card>
        ))}
      </SettingsPanel>
      {selected && <KitDialog name={selected} close={() => setSelected(null)} />}
    </SettingsSection>
  );
}
