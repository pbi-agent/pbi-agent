import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckIcon } from "lucide-react";
import { fetchComputerStatus, requestComputerPermissions } from "../../api";
import type { ComputerConfig } from "../../types";
import { FieldHint } from "../shared/FieldHint";
import { Alert, AlertDescription } from "../ui/alert";
import { Button } from "../ui/button";
import { Field, FieldContent, FieldDescription, FieldGroup, FieldSeparator, FieldLabel } from "../ui/field";
import { Spinner } from "../ui/spinner";
import { Switch } from "../ui/switch";
import { Textarea } from "../ui/textarea";
import { SettingsNote, SettingsPanel, SettingsSection } from "./settings-layout";

const statusKey = ["computer-status"];

export function ComputerSettingsSection({
  computer,
  onSave,
}: {
  computer: ComputerConfig;
  onSave: (computer: ComputerConfig) => Promise<void>;
}) {
  return (
    <SettingsSection>
      <SettingsNote>
        Lets the agent see and control desktop apps. Turn it on for a model profile with{" "}
        <strong>computer</strong> under Tool visibility. The agent then acts without asking, and
        text on screen can mislead it. Stop it from the chat, or with Esc while it uses the full
        screen.
      </SettingsNote>
      <DesktopAccessPanel />
      <LimitsPanel computer={computer} onSave={onSave} />
    </SettingsSection>
  );
}

function DesktopAccessPanel() {
  const client = useQueryClient();
  const status = useQuery({ queryKey: statusKey, queryFn: fetchComputerStatus });
  const request = useMutation({
    mutationFn: requestComputerPermissions,
    onSuccess: (data) => client.setQueryData(statusKey, data),
  });
  const checking = status.isFetching || request.isPending;
  const error = request.error ?? status.error;
  const missing = status.data?.missing_permissions ?? [];

  return (
    <SettingsPanel
      title="Desktop access"
      description="What the computer running pbi-agent allows"
      actions={
        <Button
          size="sm"
          variant="outline"
          disabled={checking}
          onClick={() => {
            request.reset();
            void status.refetch();
          }}
        >
          {checking && <Spinner data-icon="inline-start" />}
          Check again
        </Button>
      }
    >
      {error ? (
        <Alert variant="destructive">
          <AlertDescription>{error.message}</AlertDescription>
        </Alert>
      ) : !status.data ? (
        <p>Checking…</p>
      ) : !status.data.supported ? (
        <p>Computer use needs macOS or Windows.</p>
      ) : missing.length > 0 ? (
        <>
          <p>
            macOS has not granted {missing.join(" and ")}. In System Settings, open Privacy &amp;
            Security and turn on {status.data.host_app || "the app you start pbi-agent from"} there.
            Everything else you run from that app gets the same access.
          </p>
          <Button
            size="sm"
            className="self-start"
            disabled={checking}
            onClick={() => request.mutate()}
          >
            Show macOS dialogs
          </Button>
        </>
      ) : (
        <p className="flex items-center gap-2">
          <CheckIcon aria-hidden="true" className="size-4" />
          Ready
        </p>
      )}
    </SettingsPanel>
  );
}

function LimitsPanel({
  computer,
  onSave,
}: {
  computer: ComputerConfig;
  onSave: (computer: ComputerConfig) => Promise<void>;
}) {
  const saved = computer.blocked_apps.join("\n");
  const [blocked, setBlocked] = useState(saved);
  const save = useMutation({ mutationFn: onSave });

  useEffect(() => {
    setBlocked(saved);
  }, [saved]);

  return (
    <SettingsPanel title="Limits" description="These apply to every profile and project">
      <FieldGroup>
        <Field orientation="horizontal">
          <FieldContent>
            <FieldLabel htmlFor="computer-full-screen">Full-screen control</FieldLabel>
            <FieldDescription>
              Lets the agent use your real mouse and keyboard, and bring an app to the front for a
              moment when a command needs that. When off, it only works on one app at a time in the
              background.
            </FieldDescription>
          </FieldContent>
          <Switch
            id="computer-full-screen"
            checked={computer.full_screen}
            disabled={save.isPending}
            onCheckedChange={(full_screen) =>
              save.mutate({ full_screen, blocked_apps: computer.blocked_apps })
            }
          />
        </Field>
        <FieldSeparator />
        <Field>
          <div className="flex items-center gap-1">
            <FieldLabel htmlFor="computer-blocked-apps">Blocked apps</FieldLabel>
            <FieldHint label="Blocked apps">
              The first two defaults are windows: this page, and Privacy &amp; Security in macOS
              System Settings.
            </FieldHint>
          </div>
          <FieldDescription>
            One per line. The agent never sees or controls these.
          </FieldDescription>
          <Textarea
            id="computer-blocked-apps"
            rows={8}
            value={blocked}
            onChange={(event) => setBlocked(event.target.value)}
          />
        </Field>
      </FieldGroup>
      {save.error && (
        <Alert variant="destructive">
          <AlertDescription>{save.error.message}</AlertDescription>
        </Alert>
      )}
      <div className="flex justify-end">
        <Button
          type="button"
          variant="ghost"
          size="sm"
          data-settings-action-button
          disabled={save.isPending || blocked === saved}
          onClick={() =>
            save.mutate({
              full_screen: computer.full_screen,
              blocked_apps: blocked.split("\n").map((name) => name.trim()).filter(Boolean),
            })
          }
        >
          {save.isPending ? "Saving…" : "Save Changes"}
        </Button>
      </div>
    </SettingsPanel>
  );
}
