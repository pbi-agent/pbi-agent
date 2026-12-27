import { useTranslation } from "react-i18next";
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
  const { t: msg } = useTranslation("ui");
  return (
    <SettingsSection>
      <SettingsNote>
        {msg("settings.letsTheAgentSeeAndControlDesktop")}{" "}
        <strong>computer</strong> {msg("settings.underToolVisibilityTheAgentThenActs")}
      </SettingsNote>
      <DesktopAccessPanel />
      <LimitsPanel computer={computer} onSave={onSave} />
    </SettingsSection>
  );
}

function DesktopAccessPanel() {
  const { t: msg } = useTranslation("ui");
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
      title={msg("settings.desktopAccess")}
      description={msg("settings.whatTheComputerRunningPbiAgentAllows")}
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
          {msg("settings.checkAgain")}
        </Button>
      }
    >
      {error ? (
        <Alert variant="destructive">
          <AlertDescription>{error.message}</AlertDescription>
        </Alert>
      ) : !status.data ? (
        <p>{msg("settings.checking")}</p>
      ) : !status.data.supported ? (
        <p>{msg("settings.computerUseNeedsMacOSOrWindows")}</p>
      ) : missing.length > 0 ? (
        <>
          <p>
            {msg("shared.permission", {
              permissions: missing.join(msg("shared.and")),
              host: status.data.host_app || msg("settings.theAppYouStartPbiAgentFrom"),
            })}
          </p>
          <Button
            size="sm"
            className="self-start"
            disabled={checking}
            onClick={() => request.mutate()}
          >
            {msg("settings.showMacOSDialogs")}
          </Button>
        </>
      ) : (
        <p className="flex items-center gap-2">
          <CheckIcon aria-hidden="true" className="size-4" />
          {msg("settings.ready")}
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
  const { t: msg } = useTranslation("ui");
  const saved = computer.blocked_apps.join("\n");
  const [blocked, setBlocked] = useState(saved);
  const save = useMutation({ mutationFn: onSave });

  useEffect(() => {
    setBlocked(saved);
  }, [saved]);

  return (
    <SettingsPanel title={msg("common.limits")} description={msg("settings.theseApplyToEveryProfileAndProject")}>
      <FieldGroup>
        <Field orientation="horizontal">
          <FieldContent>
            <FieldLabel htmlFor="computer-full-screen">{msg("settings.fullScreenControl")}</FieldLabel>
            <FieldDescription>
              {msg("settings.letsTheAgentUseYourRealMouse")}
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
            <FieldLabel htmlFor="computer-blocked-apps">{msg("settings.blockedApps")}</FieldLabel>
            <FieldHint label={msg("settings.blockedApps")}>
              {msg("settings.theFirstTwoDefaultsAreWindowsThis")}
            </FieldHint>
          </div>
          <FieldDescription>
            {msg("settings.onePerLineTheAgentNeverSees")}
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
          {save.isPending ? msg("common.saving") : msg("settings.saveChanges")}
        </Button>
      </div>
    </SettingsPanel>
  );
}
