import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { downloadTitleModel, fetchTitleModelStatus } from "../../api";
import type { TitleConfigRequest } from "../../api-types.generated";
import type { ModelProfileView } from "../../types";
import { Alert, AlertDescription } from "../ui/alert";
import { Button } from "../ui/button";
import { ConfirmDialog } from "../ui/confirm-dialog";
import { Progress } from "../ui/progress";
import { ToggleModelSection } from "./ToggleModelSection";

const LOCAL = "__local_titles__";
const statusKey = ["title-model-status"];

export function TitleSettingsSection({ enabled, mode, profiles, profileId, onSave }: {
  enabled: boolean;
  mode: TitleConfigRequest["title_mode"];
  profiles: ModelProfileView[];
  profileId: string | null;
  onSave: (settings: TitleConfigRequest) => Promise<void>;
}) {
  const { t: msg } = useTranslation("ui");
  return (
    <ToggleModelSection
      id="title-generation"
      title={msg("settings.titleGeneration")}
      description={msg("settings.titleDescription")}
      label={msg("settings.generateTitles")}
      toggleDescription={msg("settings.titleToggleDescription")}
      modelDescription={msg("settings.titleModelDescription")}
      enabled={enabled}
      profiles={profiles}
      profileId={mode === "local" ? LOCAL : profileId}
      extraOption={{ value: LOCAL, label: msg("settings.titleLocal") }}
      onSave={(checked, value) => onSave({
        generate_titles: checked,
        title_mode: value === LOCAL ? "local" : "model",
        title_profile_id: value === LOCAL ? null : value,
      })}
    >
      {mode === "local" && <LocalTitleModel />}
    </ToggleModelSection>
  );
}

function LocalTitleModel() {
  const { t: msg } = useTranslation("ui");
  const [confirm, setConfirm] = useState(false);
  const client = useQueryClient();
  const { data, error } = useQuery({
    queryKey: statusKey,
    queryFn: fetchTitleModelStatus,
    refetchInterval: (query) => query.state.data?.state === "downloading" ? 1500 : false,
  });
  const download = useMutation({
    mutationFn: downloadTitleModel,
    onSuccess: (status) => client.setQueryData(statusKey, status),
  });
  if (!data) return error ? <Alert variant="destructive"><AlertDescription>{error.message}</AlertDescription></Alert> : null;
  if (data.state === "ready" || data.state === "unsupported") {
    return <p>{data.state === "ready" ? msg("settings.titleReady") : msg("settings.titleUnavailable")}</p>;
  }
  if (data.state === "downloading") {
    const percent = Math.floor(100 * data.downloaded_bytes / Math.max(data.total_bytes, 1));
    return (
      <div className="flex flex-col gap-2">
        {msg("settings.titleProgress", { percent })}
        <Progress aria-label={msg("settings.titleDownload")} value={percent} />
      </div>
    );
  }
  const size = msg("settings.mb", { value0: Math.round(data.total_bytes / 1_000_000) });
  return (
    <div className="flex flex-col items-start gap-3">
      <p>{msg("settings.titleMissing")}</p>
      {(data.state === "failed" || download.error) && (
        <Alert variant="destructive">
          <AlertDescription>{download.error?.message ?? data.error ?? msg("settings.titleFailed")}</AlertDescription>
        </Alert>
      )}
      <Button variant="outline" disabled={download.isPending} onClick={() => setConfirm(true)}>
        {msg("settings.titleDownload")} ({size})
      </Button>
      <ConfirmDialog
        open={confirm}
        onOpenChange={setConfirm}
        tone="default"
        title={msg("settings.titleConfirm")}
        description={msg("settings.titleConfirmDetails", { size })}
        confirmLabel={msg("settings.titleAccept")}
        onConfirm={() => download.mutate()}
      />
    </div>
  );
}
