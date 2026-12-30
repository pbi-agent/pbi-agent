import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, AlertDescription } from "../ui/alert";
import { Switch } from "../ui/switch";
import { SettingsPanel } from "./settings-layout";

type Stored = { enabled: boolean };

/** One on/off setting the server stores behind its own endpoint. */
export function StoredSwitchSection({ id, title, description, load, change }: {
  id: string;
  title: string;
  description: string;
  load: () => Promise<Stored>;
  change: (enabled: boolean) => Promise<Stored>;
}) {
  const queryKey = [`${id}-settings`];
  const client = useQueryClient();
  const { data, error } = useQuery({ queryKey, queryFn: load, gcTime: 0 });
  const save = useMutation({
    mutationFn: change,
    onSuccess: (value) => client.setQueryData(queryKey, value),
    onError: () => void client.invalidateQueries({ queryKey }),
  });
  const message = error?.message ?? save.error?.message;
  return (
    <SettingsPanel
      id={`settings-${id}`}
      title={title}
      description={description}
      actions={
        <Switch
          aria-label={title}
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
