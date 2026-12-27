import { useTranslation } from "react-i18next";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { PinIcon, Trash2Icon } from "lucide-react";
import { useSettingsDialog } from "../../hooks/useSettingsDialog";
import { changePersonalMemory, fetchPersonalMemory } from "../../api";
import type { MemoryChange, PersonalMemory } from "../../api-types.generated";
import { Alert, AlertDescription } from "../ui/alert";
import { Button } from "../ui/button";
import { Field, FieldLabel } from "../ui/field";
import { FormDialog } from "../ui/form-dialog";
import { Input } from "../ui/input";
import { Switch } from "../ui/switch";
import { Textarea } from "../ui/textarea";
import { SettingsPanel } from "./settings-layout";

type DialogState = {
  action: "add" | "update" | "delete" | "clear";
  entry?: PersonalMemory;
};
const queryKey = ["personal-memory"];

export function PersonalMemoryPanel() {
  const { t: msg } = useTranslation("ui");
  const client = useQueryClient();
  const { data, error } = useQuery({
    queryKey,
    queryFn: fetchPersonalMemory,
    gcTime: 0,
  });
  const [dialog, setDialog] = useState<DialogState | null>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const { memoryRequested, clearMemoryRequest } = useSettingsDialog();
  const settled = Boolean(data || error);
  // Wait for the entries: the panel is too short to reach the top without them.
  useEffect(() => {
    if (!memoryRequested || !settled) return;
    panelRef.current?.scrollIntoView({ block: "start" });
    clearMemoryRequest();
  }, [memoryRequested, settled, clearMemoryRequest]);
  const save = useMutation({
    mutationFn: changePersonalMemory,
    onSuccess: (state) => {
      client.setQueryData(queryKey, state);
      setDialog(null);
    },
    onError: () => void client.invalidateQueries({ queryKey }),
  });
  function open(next: DialogState | null) {
    save.reset();
    setDialog(next);
  }
  const message = error?.message ?? save.error?.message;
  return (
    <SettingsPanel
      ref={panelRef}
      title={msg("settings.personalMemory")}
      description={msg("settings.automaticallyLearnPreferencesAndSendSavedMemories")}
      actions={
        data && (
          <Switch
            aria-label={msg("settings.personalMemory")}
            checked={data.enabled}
            disabled={save.isPending}
            onCheckedChange={(enabled) => save.mutate({ action: "settings", enabled })}
          />
        )
      }
    >
      {!dialog && message && (
        <Alert variant="destructive">
          <AlertDescription>{message}</AlertDescription>
        </Alert>
      )}
      {data && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2 text-sm font-medium">
            {msg("settings.savedMemories")}{data.entries.length}/50)
            <Button
              size="sm"
              variant="ghost"
              disabled={save.isPending || data.entries.length >= 50}
              onClick={() => open({ action: "add" })}
            >
              {msg("settings.addMemory")}
            </Button>
          </div>
          {data.entries.map((entry) => (
            <div key={entry.id} className="flex flex-col gap-1 border-t pt-3 text-sm">
              <div className="break-words">{entry.content}</div>
              <div className="flex flex-wrap items-center gap-1">
                <span className="mr-auto flex gap-3 text-xs text-muted-foreground">
                  <span>{entry.category.replaceAll("_", " ")}</span>
                  <span>{entry.source}</span>
                </span>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={save.isPending}
                  aria-pressed={entry.pinned}
                  onClick={() =>
                    save.mutate({
                      action: "update",
                      id: entry.id,
                      updated_at: entry.updated_at,
                      pinned: !entry.pinned,
                    })
                  }
                >
                  {entry.pinned && <PinIcon data-icon="inline-start" />}
                  {entry.pinned ? msg("settings.unpin") : msg("settings.pin")}
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={save.isPending}
                  onClick={() => open({ action: "update", entry })}
                >
                  {msg("common.editAction")}
                </Button>
                <Button
                  size="sm"
                  variant="destructive"
                  disabled={save.isPending}
                  onClick={() => open({ action: "delete", entry })}
                >
                  <Trash2Icon data-icon="inline-start" />
                  {msg("common.delete")}
                </Button>
              </div>
            </div>
          ))}
          {!!data.entries.length && (
            <Button
              variant="outline"
              disabled={save.isPending}
              onClick={() => open({ action: "clear" })}
            >
              {msg("settings.clearAllMemories")}
            </Button>
          )}
        </>
      )}
      {dialog && (
        <MemoryDialog
          dialog={dialog}
          onClose={() => open(null)}
          onSave={save.mutate}
          pending={save.isPending}
          error={message}
        />
      )}
    </SettingsPanel>
  );
}

function MemoryDialog({
  dialog: { action, entry },
  onClose,
  onSave,
  pending,
  error,
}: {
  dialog: DialogState;
  onClose: () => void;
  onSave: (change: MemoryChange) => void;
  pending: boolean;
  error?: string;
}) {
  const { t: msg } = useTranslation("ui");
  const deleting = action === "clear" || action === "delete";
  const title = {
    add: msg("settings.addMemory"),
    update: msg("settings.editMemory"),
    delete: msg("settings.deleteMemory"),
    clear: msg("settings.clearAllMemories"),
  }[action];
  return (
    <FormDialog
      open
      title={title}
      isPending={pending}
      error={error}
      onOpenChange={(open) => {
        if (!open && !pending) onClose();
      }}
      primaryAction={{
        label: deleting ? title : msg("settings.saveMemory"),
        variant: deleting ? "destructive" : "default",
      }}
      onSubmit={(event) => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        onSave({
          action,
          id: entry?.id,
          updated_at: entry?.updated_at,
          ...(!deleting && {
            category: form.get("category") as string,
            content: form.get("content") as string,
          }),
        });
      }}
    >
      {deleting ? (
        <p>
          {msg("settings.thisCannotBeUndone")} {entry?.content ?? msg("settings.includesPinnedMemories")}
        </p>
      ) : (
        <>
          <Field>
            <FieldLabel htmlFor="memory-category">{msg("settings.category")}</FieldLabel>
            <Input
              id="memory-category"
              name="category"
              required
              pattern="[a-z][a-z_]{0,29}"
              title={msg("settings.useLowercaseLettersAndUnderscores")}
              defaultValue={entry?.category ?? "general"}
            />
          </Field>
          <Field>
            <FieldLabel htmlFor="memory-content">{msg("settings.memory")}</FieldLabel>
            <Textarea
              id="memory-content"
              name="content"
              required
              maxLength={300}
              defaultValue={entry?.content}
            />
          </Field>
        </>
      )}
    </FormDialog>
  );
}
