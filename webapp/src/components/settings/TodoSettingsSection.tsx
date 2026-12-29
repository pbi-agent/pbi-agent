import { useTranslation } from "react-i18next";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { changeTodoSettings, fetchTodoSettings } from "../../api";
import { Alert, AlertDescription } from "../ui/alert";
import { Switch } from "../ui/switch";
import { SettingsPanel } from "./settings-layout";

const queryKey = ["todo-settings"];

export function TodoSettingsSection() {
  const { t } = useTranslation("settings");
  const client = useQueryClient();
  const { data, error } = useQuery({ queryKey, queryFn: fetchTodoSettings, gcTime: 0 });
  const save = useMutation({
    mutationFn: changeTodoSettings,
    onSuccess: (value) => client.setQueryData(queryKey, value),
    onError: () => void client.invalidateQueries({ queryKey }),
  });
  const message = error?.message ?? save.error?.message;
  return (
    <SettingsPanel
      id="settings-todo"
      title={t("trackSteps")}
      description={t("todoDescription")}
      actions={
        <Switch
          aria-label={t("trackSteps")}
          checked={data?.enabled ?? false}
          disabled={!data || save.isPending}
          onCheckedChange={(enabled) => save.mutate(enabled)}
        />
      }
    >
      {message && <Alert variant="destructive"><AlertDescription>{message}</AlertDescription></Alert>}
    </SettingsPanel>
  );
}
