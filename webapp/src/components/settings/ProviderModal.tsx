import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import { useState, type FormEvent } from "react";
import type { ConfigOptions, ProviderView } from "../../types";
import { FieldHint } from "../shared/FieldHint";
import { Alert, AlertDescription } from "../ui/alert";
import { Badge } from "../ui/badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../ui/select";
import { FormDialog } from "../ui/form-dialog";
import { Field, FieldGroup, FieldLabel } from "../ui/field";
import { Input } from "../ui/input";
import { ToggleGroup, ToggleGroupItem } from "../ui/toggle-group";

type SecretMode = "none" | "env_var" | "plaintext";

interface FormState {
  name: string;
  id: string;
  kind: string;
  auth_mode: string;
  secretMode: SecretMode;
  api_key: string;
  api_key_env: string;
  responses_url: string;
  generic_api_url: string;
  google_cloud_project: string;
  google_cloud_location: string;
}

function initForm(provider?: ProviderView, options?: ConfigOptions): FormState {
  if (provider) {
    return {
      name: provider.name,
      id: provider.id,
      kind: provider.kind,
      auth_mode: provider.auth_mode,
      secretMode:
        provider.secret_source === "env_var"
          ? "env_var"
          : provider.secret_source === "plaintext"
            ? "plaintext"
            : "none",
      api_key: "",
      api_key_env: provider.secret_env_var ?? "",
      responses_url: provider.responses_url ?? "",
      generic_api_url: provider.generic_api_url ?? "",
      google_cloud_project: provider.google_cloud_project ?? "",
      google_cloud_location: provider.google_cloud_location ?? "",
    };
  }

  const defaultKind = options?.provider_kinds[0] ?? "openai";
  const defaultMeta = options?.provider_metadata[defaultKind];
  return {
    name: "",
    id: "",
    kind: defaultKind,
    auth_mode: defaultMeta?.default_auth_mode ?? "api_key",
    secretMode: "env_var",
    api_key: "",
    api_key_env: defaultApiKeyEnv(defaultKind),
    responses_url: "",
    generic_api_url: "",
    google_cloud_project: "",
    google_cloud_location: "",
  };
}

function defaultApiKeyEnv(providerKind: string): string {
  if (providerKind === "azure") return "AZURE_API_KEY";
  if (providerKind === "openai") return "OPENAI_API_KEY";
  if (providerKind === "xai") return "XAI_API_KEY";
  if (providerKind === "google") return "GEMINI_API_KEY";
  if (providerKind === "google_gcp") return "GOOGLE_API_KEY";
  if (providerKind === "anthropic") return "ANTHROPIC_API_KEY";
  if (providerKind === "generic") return "GENERIC_API_KEY";
  if (providerKind === "deepgram") return "DEEPGRAM_API_KEY";
  if (providerKind === "elevenlabs") return "ELEVENLABS_API_KEY";
  return "";
}

function responsesUrlLabel(providerKind: string): string {
  return providerKind === "azure"
    ? msg("settings.azureEndpointURL")
    : msg("settings.responsesURLOverride");
}

function responsesUrlPlaceholder(
  providerKind: string,
  defaultResponsesUrl: string | null | undefined,
): string {
  if (providerKind === "azure") {
    return "https://<resource>.openai.azure.com/openai/v1/responses";
  }
  return defaultResponsesUrl ?? "https://api.example.com/v1/responses";
}

function isSttOnlyProviderKind(
  providerKind: string,
  options: ConfigOptions,
): boolean {
  const metadata = options.provider_metadata[providerKind];
  return (
    metadata?.supports_stt === true &&
    metadata.supports_model_profiles !== true
  );
}

function ProviderKindOptionLabel({
  providerKind,
  options,
}: {
  providerKind: string;
  options: ConfigOptions;
}) {
  return (
    <span className="flex min-w-0 items-center gap-2">
      <span className="truncate">
        {options.provider_metadata[providerKind]?.label ?? providerKind}
      </span>
      {isSttOnlyProviderKind(providerKind, options) ? (
        <Badge
          size="meta"
          variant="info"
        >
          STT
        </Badge>
      ) : null}
    </span>
  );
}

export type ProviderPayload = {
  id?: string | null;
  name: string;
  kind: string;
  auth_mode?: string | null;
  api_key?: string | null;
  api_key_env?: string | null;
  responses_url?: string | null;
  generic_api_url?: string | null;
  google_cloud_project?: string | null;
  google_cloud_location?: string | null;
};

interface Props {
  provider?: ProviderView;
  options: ConfigOptions;
  onSave: (payload: ProviderPayload) => Promise<void>;
  onClose: () => void;
}

function ProviderCredentials({ form, set, isEdit, accountAuthLabel }: {
  form: FormState;
  set: (updates: Partial<FormState>) => void;
  isEdit: boolean;
  accountAuthLabel?: string | null;
}) {
  const { t: msg } = useTranslation("ui");
  const isApiKeyAuth = form.auth_mode === "api_key";
  const secretModes: { value: SecretMode; label: string }[] = [
    { value: "env_var", label: msg("settings.envVar") },
    { value: "plaintext", label: msg("settings.apiKey") },
    { value: "none", label: msg("settings.none") },
  ];

  return (
    <>
      {isApiKeyAuth ? (
        <Field>
          <FieldLabel>{msg("settings.credentialSource")}</FieldLabel>
          <ToggleGroup
            type="single"
            value={form.secretMode}
            onValueChange={(value) => {
              if (value) set({ secretMode: value as SecretMode });
            }}
            data-settings-secret-mode-tabs=""
            aria-label={msg("settings.credentialSource")}
            className="grid w-full grid-cols-1 sm:flex sm:w-fit"
            spacing={1}
            variant="outline"
          >
            {secretModes.map(({ value, label }) => (
              <ToggleGroupItem key={value} value={value}>
                {label}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
        </Field>
      ) : (
        <Alert>
          <AlertDescription>
            {msg("settings.saveThisProviderToContinueDirectlyInto")} {accountAuthLabel ?? msg("shared.account")}.
          </AlertDescription>
        </Alert>
      )}

      {isApiKeyAuth && form.secretMode === "env_var" && (
        <Field>
          <FieldLabel>{msg("settings.environmentVariableName")}</FieldLabel>
          <Input
            name="api-key-env"
            data-settings-input=""
            value={form.api_key_env}
            onChange={(e) => set({ api_key_env: e.target.value })}
            placeholder={msg("settings.eGOPENAIAPIKEY")}
          />
        </Field>
      )}

      {isApiKeyAuth && form.secretMode === "plaintext" && (
        <Field>
          <FieldLabel>
            {msg("settings.apiKey")}
            {isEdit ? ` ${msg("settings.leaveBlankToKeepCurrent")}` : ""}
          </FieldLabel>
          <Input
            name="api-key"
            data-settings-input=""
            type="password"
            value={form.api_key}
            onChange={(e) => set({ api_key: e.target.value })}
            placeholder={isEdit ? msg("settings.enterNewKeyToUpdate") : "sk-…"}
            autoComplete="new-password"
          />
        </Field>
      )}
    </>
  );
}

export function ProviderModal({ provider, options, onSave, onClose }: Props) {
  const { t: msg } = useTranslation("ui");
  const isEdit = !!provider;
  const [form, setForm] = useState<FormState>(() =>
    initForm(provider, options),
  );
  const [isPending, setIsPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function set(updates: Partial<FormState>) {
    setForm((prev) => {
      const next = { ...prev, ...updates };
      if (updates.kind && updates.kind !== prev.kind) {
        const nextMeta = options.provider_metadata[updates.kind];
        next.auth_mode = nextMeta?.default_auth_mode ?? "api_key";
        if (prev.secretMode === "env_var") {
          next.api_key_env = defaultApiKeyEnv(updates.kind);
        }
        next.responses_url = "";
        next.generic_api_url = "";
        next.google_cloud_project = "";
        next.google_cloud_location = "";
      }
      return next;
    });
  }

  const kindMeta = options.provider_metadata[form.kind];
  const authModes = kindMeta?.auth_modes ?? ["api_key"];
  const showAuthModePicker = authModes.length > 1;
  const isApiKeyAuth = form.auth_mode === "api_key";

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setIsPending(true);
    setError(null);

    const payload: ProviderPayload = {
      name: form.name.trim(),
      kind: form.kind,
      auth_mode: form.auth_mode,
    };

    if (!isEdit && form.id.trim()) {
      payload.id = form.id.trim();
    }

    if (isApiKeyAuth) {
      if (form.secretMode === "env_var") {
        payload.api_key_env = form.api_key_env.trim() || null;
        payload.api_key = null;
      } else if (form.secretMode === "plaintext") {
        const trimmedKey = form.api_key.trim();
        if (trimmedKey) {
          payload.api_key = trimmedKey;
        } else if (!isEdit) {
          payload.api_key = null;
        }
        payload.api_key_env = null;
      } else {
        payload.api_key = null;
        payload.api_key_env = null;
      }
    } else {
      payload.api_key = null;
      payload.api_key_env = null;
    }

    if (kindMeta?.supports_responses_url) {
      payload.responses_url = form.responses_url.trim() || null;
      payload.generic_api_url = null;
    } else if (kindMeta?.supports_generic_api_url) {
      payload.generic_api_url = form.generic_api_url.trim() || null;
      payload.responses_url = null;
    } else {
      payload.responses_url = null;
      payload.generic_api_url = null;
    }

    if (form.kind === "google_gcp") {
      payload.google_cloud_project = form.google_cloud_project.trim() || null;
      payload.google_cloud_location = form.google_cloud_location.trim() || null;
    } else {
      payload.google_cloud_project = null;
      payload.google_cloud_location = null;
    }

    try {
      await onSave(payload);
    } catch (err) {
      setError((err as Error).message);
      setIsPending(false);
    }
  }

  const authModeMetadata = kindMeta?.auth_mode_metadata ?? {};
  const selectedAuthModeMetadata = authModeMetadata[form.auth_mode];
  const accountAuthLabel = selectedAuthModeMetadata?.account_label;

  return (
    <FormDialog
      open
      onOpenChange={(open) => {
        if (!open && !isPending) onClose();
      }}
      title={isEdit ? msg("settings.editProvider") : msg("settings.addProvider")}
      onSubmit={(event) => {
        void handleSubmit(event);
      }}
      isPending={isPending}
      error={error}
      primaryAction={{
        label: isEdit ? msg("settings.saveChanges") : msg("settings.addProvider"),
        pendingLabel: msg("common.saving"),
      }}
      onCancel={onClose}
    >
            <FieldGroup>
              <Field>
                <FieldLabel>{msg("common.name")}</FieldLabel>
                <Input
                  name="provider-name"
                  data-settings-input=""
                  value={form.name}
                  onChange={(e) => set({ name: e.target.value })}
                  required
                  autoFocus
                  placeholder={msg("settings.eGMyOpenAI")}
                />
              </Field>

              {!isEdit && (
                <Field>
                  <FieldLabel>{msg("settings.idOptional")}</FieldLabel>
                  <Input
                    name="provider-id"
                    data-settings-input=""
                    value={form.id}
                    onChange={(e) => set({ id: e.target.value })}
                    placeholder={msg("settings.autoGeneratedFromName")}
                  />
                </Field>
              )}

              <Field>
                <div className="flex items-center gap-1">
                  <FieldLabel>{msg("settings.kind")}</FieldLabel>
                  {kindMeta?.description && (
                    <FieldHint label={msg("settings.kind")}>{kindMeta.description}</FieldHint>
                  )}
                </div>
                <Select
                  value={form.kind}
                  onValueChange={(value) => set({ kind: value })}
                >
                  <SelectTrigger
                    data-settings-select=""
                    className="w-full"
                    aria-label={msg("settings.kind")}
                  >
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {options.provider_kinds.map((k) => (
                      <SelectItem key={k} value={k}>
                        <ProviderKindOptionLabel
                          providerKind={k}
                          options={options}
                        />
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </Field>

              {showAuthModePicker && (
                <Field>
                  <FieldLabel>{msg("settings.authentication")}</FieldLabel>
                  <ToggleGroup
                    type="single"
                    value={form.auth_mode}
                    onValueChange={(value) => {
                      if (value) set({ auth_mode: value });
                    }}
                    data-settings-auth-mode-tabs=""
                    aria-label={msg("settings.authentication")}
                    className="max-w-full flex-wrap"
                    spacing={1}
                    variant="outline"
                  >
                    {authModes.map((authMode) => (
                      <ToggleGroupItem key={authMode} value={authMode}>
                        {authModeMetadata[authMode]?.label ?? authMode}
                      </ToggleGroupItem>
                    ))}
                  </ToggleGroup>
                </Field>
              )}

              <ProviderCredentials
                form={form}
                set={set}
                isEdit={isEdit}
                accountAuthLabel={accountAuthLabel}
              />

              {kindMeta?.supports_responses_url && (
                <Field>
                  <div className="flex items-center gap-1">
                    <FieldLabel>{responsesUrlLabel(form.kind)}</FieldLabel>
                    {form.kind === "azure" && (
                      <FieldHint label={responsesUrlLabel(form.kind)}>
                        {msg("settings.requestsFollowTheURLPathOpenaiV1")}
                      </FieldHint>
                    )}
                  </div>
                  <Input
                    name="responses-url"
                    data-settings-input=""
                    type="text"
                    value={form.responses_url}
                    onChange={(e) => set({ responses_url: e.target.value })}
                    placeholder={responsesUrlPlaceholder(
                      form.kind,
                      kindMeta.default_responses_url,
                    )}
                    required={form.kind === "azure"}
                  />
                </Field>
              )}

              {kindMeta?.supports_generic_api_url && (
                <Field>
                  <FieldLabel>{msg("settings.apiBaseURL")}</FieldLabel>
                  <Input
                    name="generic-api-url"
                    data-settings-input=""
                    type="text"
                    value={form.generic_api_url}
                    onChange={(e) => set({ generic_api_url: e.target.value })}
                    placeholder={
                      kindMeta.default_generic_api_url ??
                      "https://api.example.com/v1"
                    }
                  />
                </Field>
              )}

              {form.kind === "google_gcp" && (
                <>
                  <Field>
                    <div className="flex items-center gap-1">
                      <FieldLabel>{msg("settings.googleCloudProject")}</FieldLabel>
                      <FieldHint label={msg("settings.googleCloudProject")}>
                        {msg("settings.requiredForGrokAnthropicAndDeepSeekOn")}
                      </FieldHint>
                    </div>
                    <Input
                      name="google-cloud-project"
                      data-settings-input=""
                      type="text"
                      value={form.google_cloud_project}
                      onChange={(e) =>
                        set({ google_cloud_project: e.target.value })
                      }
                      placeholder="my-gcp-project"
                    />
                  </Field>

                  <Field>
                    <div className="flex items-center gap-1">
                      <FieldLabel>{msg("settings.googleCloudLocation")}</FieldLabel>
                      <FieldHint label={msg("settings.googleCloudLocation")}>
                        {msg("settings.setARegionSuchAsUsCentral1")}
                      </FieldHint>
                    </div>
                    <Input
                      name="google-cloud-location"
                      data-settings-input=""
                      type="text"
                      value={form.google_cloud_location}
                      onChange={(e) =>
                        set({ google_cloud_location: e.target.value })
                      }
                      placeholder="global"
                    />
                  </Field>
                </>
              )}
            </FieldGroup>
    </FormDialog>
  );
}
