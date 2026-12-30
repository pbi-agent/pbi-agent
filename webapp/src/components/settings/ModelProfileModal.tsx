import { useTranslation } from "react-i18next";
import type { UIMessage } from "@/i18n";
import { ChevronRightIcon } from "lucide-react";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { fetchProviderModels } from "../../api";
import type {
  ConfigOptions,
  ModelProfileView,
  ProviderModelListPayload,
  ProviderModelView,
  ProviderView,
} from "../../types";
import { EMPTY_SELECT_VALUE, fromSelectValue, toSelectValue } from "../../lib/selectValues";
import { FieldHint } from "../shared/FieldHint";
import { Alert, AlertDescription } from "../ui/alert";
import { Button } from "../ui/button";
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "../ui/collapsible";
import { FormDialog } from "../ui/form-dialog";
import {
  Field,
  FieldContent,
  FieldDescription,
  FieldGroup,
  FieldLabel,
  FieldLegend,
  FieldSet,
} from "../ui/field";
import { Input } from "../ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../ui/select";
import { Switch } from "../ui/switch";
import { CORE_TOOLS, TOOL_VISIBILITY_OPTIONS, type ToolName } from "./builtinTools";

const summaryLabels = {
  auto: "settings.summaryAuto",
  none: "settings.summaryNone",
  concise: "settings.summaryConcise",
  detailed: "settings.summaryDetailed",
  summarized: "settings.summarySummarized",
  omitted: "settings.summaryOmitted",
} as const;

function summaryOptions(provider?: ProviderView): readonly (keyof typeof summaryLabels)[] {
  switch (provider?.kind) {
    case "google":
      return ["auto", "none"];
    case "anthropic":
      return ["auto", "summarized", "omitted"];
    case "azure":
    case "openai":
    case "chatgpt":
      if (provider.kind === "azure" && !/\/openai\/v1\/responses\/*(?:[?#]|$)/i.test(provider.responses_url ?? "")) {
        return [];
      }
      return ["auto", "concise", "detailed", "none"];
    default:
      return [];
  }
}

function ReasoningSummaryField({ provider, value, onChange }: {
  provider?: ProviderView;
  value: string;
  onChange: (value: string) => void;
}) {
  const { t: msg } = useTranslation("ui");
  const choices = summaryOptions(provider);
  if (!choices.length) return null;
  const hint = provider?.kind === "google"
    ? "settings.geminiSummaryHint"
    : provider?.kind === "anthropic"
      ? "settings.anthropicSummaryHint"
      : "settings.reasoningSummaryHint";
  return (
    <Field>
      <div className="flex items-center gap-1">
        <FieldLabel>{msg("settings.reasoningSummary")}</FieldLabel>
        <FieldHint label={msg("settings.reasoningSummary")}>
          {msg(hint)}
        </FieldHint>
      </div>
      <Select
        value={value}
        onValueChange={onChange}
      >
        <SelectTrigger
          aria-label={msg("settings.reasoningSummary")}
          data-settings-select
        >
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {choices.map((choice) => (
            <SelectItem key={choice} value={choice}>{msg(summaryLabels[choice])}</SelectItem>
          ))}
        </SelectContent>
      </Select>
    </Field>
  );
}

interface FormState {
  name: string;
  provider_id: string;
  model: string;
  reasoning_effort: string;
  reasoning_mode: string;
  reasoning_summary: string;
  max_tokens: string;
  service_tier: string;
  allowed_tools: ToolName[];
  max_tool_workers: string;
  max_retries: string;
  compact_threshold: string;
}

function initForm(
  profile?: ModelProfileView,
  providers?: ProviderView[],
): FormState {
  if (profile) {
    return {
      name: profile.name,
      provider_id: profile.provider_id,
      model: profile.model ?? "",
      reasoning_effort: profile.reasoning_effort ?? "",
      reasoning_mode: profile.reasoning_mode ?? "",
      reasoning_summary: profile.reasoning_summary ?? "auto",
      max_tokens: profile.max_tokens?.toString() ?? "",
      service_tier: profile.service_tier ?? "",
      allowed_tools: normalizeToolNames(profile.allowed_tools),
      max_tool_workers: profile.max_tool_workers?.toString() ?? "",
      max_retries: profile.max_retries?.toString() ?? "",
      compact_threshold: profile.compact_threshold?.toString() ?? "",
    };
  }
  return {
    name: "",
    provider_id: providers?.[0]?.id ?? "",
    model: "",
    reasoning_effort: "",
    reasoning_mode: "",
    reasoning_summary: "auto",
    max_tokens: "",
    service_tier: "",
    allowed_tools: [...CORE_TOOLS],
    max_tool_workers: "",
    max_retries: "",
    compact_threshold: "",
  };
}

export type ProfilePayload = {
  name: string;
  provider_id: string;
  model?: string | null;
  sub_agent_model?: string | null;
  reasoning_effort?: string | null;
  reasoning_mode?: string | null;
  reasoning_summary?: string | null;
  max_tokens?: number | null;
  service_tier?: string | null;
  allowed_tools?: ToolName[] | null;
  max_tool_workers?: number | null;
  max_retries?: number | null;
  compact_threshold?: number | null;
};

interface Props {
  profile?: ModelProfileView;
  providers: ProviderView[];
  options: ConfigOptions;
  onSave: (payload: ProfilePayload) => Promise<void>;
  onClose: () => void;
}

function toInt(s: string): number | null {
  const n = parseInt(s, 10);
  return isNaN(n) ? null : n;
}

function normalizeToolNames(
  allowedTools: string[] | null | undefined,
): ToolName[] {
  if (allowedTools === null || allowedTools === undefined) {
    return [...CORE_TOOLS];
  }
  const allowed = new Set(allowedTools);
  return TOOL_VISIBILITY_OPTIONS.filter((item) => allowed.has(item.id)).map(
    (item) => item.id,
  );
}

function serializeToolNames(
  allowedTools: ToolName[],
): ToolName[] | null {
  const selected = TOOL_VISIBILITY_OPTIONS.filter((item) =>
    allowedTools.includes(item.id),
  ).map((item) => item.id);
  return selected.length === CORE_TOOLS.length &&
    CORE_TOOLS.every((name) => selected.includes(name))
    ? null
    : selected;
}

function formatModelLabel(model: ProviderModelView): string {
  if (model.display_name && model.display_name !== model.id) {
    return `${model.display_name} (${model.id})`;
  }
  return model.id;
}

function currentModelOption(
  value: string,
  providerModels: ProviderModelListPayload | null,
  msg: UIMessage,
): { value: string; label: string } | null {
  const trimmed = value.trim();
  if (!trimmed) {
    return null;
  }
  if (!providerModels) {
    return { value: trimmed, label: msg("settings.custom", { value0: trimmed }) };
  }
  const matched = providerModels.models.find(
    (model) => model.id === trimmed || model.aliases.includes(trimmed),
  );
  if (!matched) {
    return { value: trimmed, label: msg("settings.custom", { value0: trimmed }) };
  }
  if (matched.id === trimmed) {
    return null;
  }
  return {
    value: trimmed,
    label: msg("settings.aliasFor", { value0: trimmed, value1: matched.id }),
  };
}

type ReasoningCapabilityField =
  | "supported_reasoning_efforts"
  | "supported_reasoning_modes";

function compatibleReasoningValuesForModels(
  modelValue: string,
  subAgentModelValue: string,
  providerModels: ProviderModelListPayload | null,
  capabilityField: ReasoningCapabilityField,
  fallbackValues: string[] | null,
): string[] {
  const modelValues = [
    modelValue,
    ...(subAgentModelValue.trim() ? [subAgentModelValue] : []),
  ];
  const valuesByModel = modelValues.map((value) => {
    const selectedModel = value.trim();
    if (!selectedModel && fallbackValues === null) {
      return [];
    }
    const model = providerModels?.models.find(
      (item) =>
        item.id === selectedModel || item.aliases.includes(selectedModel),
    );
    const configuredValues = model?.[capabilityField] ?? [];
    const values =
      configuredValues.length > 0
        ? configuredValues
        : (fallbackValues ?? []);
    return [...new Set(values)];
  });
  return valuesByModel
    .slice(1)
    .reduce(
      (compatible, values) =>
        compatible.filter((value) => values.includes(value)),
      valuesByModel[0] ?? [],
    );
}

interface ValueControlProps {
  label: string;
  name: string;
  value: string;
  placeholder?: string;
  options: Array<{ value: string; label: string }>;
  onChange: (value: string) => void;
  selectAvailable?: boolean;
}

/** Select from known values, or type one when the provider cannot list any. */
function ValueControl({
  label,
  name,
  value,
  placeholder,
  options,
  onChange,
  selectAvailable = true,
}: ValueControlProps) {
  const { t: msg } = useTranslation("ui");
  if (!selectAvailable) {
    return (
      <Field>
        <FieldLabel htmlFor={`profile-${name}`}>{label}</FieldLabel>
        <Input
          id={`profile-${name}`}
          name={name}
          data-settings-input
          value={value}
          onChange={(event) => onChange(event.target.value)}
          placeholder={placeholder}
        />
      </Field>
    );
  }
  return (
    <Field>
      <FieldLabel>{label}</FieldLabel>
      <Select
        value={toSelectValue(value)}
        onValueChange={(nextValue) => onChange(fromSelectValue(nextValue))}
      >
        <SelectTrigger aria-label={label} data-settings-select>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={EMPTY_SELECT_VALUE}>
            {msg("settings.providerDefault")}
          </SelectItem>
          {options.map((option) => (
            <SelectItem key={option.value} value={option.value}>
              {option.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </Field>
  );
}

function modelChoices(value: string, providerModels: ProviderModelListPayload | null, msg: UIMessage) {
  if (!providerModels) return [];
  const choices = providerModels.models.map((model) => ({
    value: model.id,
    label: formatModelLabel(model),
  }));
  const current = currentModelOption(value, providerModels, msg);
  return current ? [current, ...choices] : choices;
}

function useModelDiscovery(
  form: FormState,
  subAgentModel: string,
  options: ConfigOptions,
) {
  const { t: msg } = useTranslation("ui");
  const [providerModels, setProviderModels] =
    useState<ProviderModelListPayload | null>(null);
  const [providerModelsPending, setProviderModelsPending] = useState(false);
  const [providerModelsError, setProviderModelsError] = useState<string | null>(
    null,
  );
  const discoveredModelsAvailable = Boolean(
    providerModels &&
    providerModels.discovery_supported &&
    !providerModels.error &&
    providerModels.models.length > 0,
  );
  const modelOptions = useMemo(
    () => modelChoices(form.model, providerModels, msg),
    [form.model, providerModels, msg],
  );
  const reasoningEfforts = useMemo(
    () =>
      compatibleReasoningValuesForModels(
        form.model,
        subAgentModel,
        providerModels,
        "supported_reasoning_efforts",
        options.reasoning_efforts,
      ),
    [
      form.model,
      subAgentModel,
      options.reasoning_efforts,
      providerModels,
    ],
  );
  const reasoningEffortOptions = useMemo(() => {
    const currentEffort = form.reasoning_effort.trim();
    const extraOptions =
      currentEffort && !reasoningEfforts.includes(currentEffort)
        ? [{ value: currentEffort, label: msg("settings.custom", { value0: currentEffort }) }]
        : [];
    return [
      ...extraOptions,
      ...reasoningEfforts.map((effort) => ({
        value: effort,
        label: effort,
      })),
    ];
  }, [form.reasoning_effort, reasoningEfforts, msg]);
  const reasoningModes = useMemo(
    () =>
      compatibleReasoningValuesForModels(
        form.model,
        subAgentModel,
        providerModels,
        "supported_reasoning_modes",
        null,
      ),
    [form.model, subAgentModel, providerModels],
  );

  useEffect(() => {
    let cancelled = false;
    if (!form.provider_id) {
      return () => {
        cancelled = true;
      };
    }

    queueMicrotask(() => {
      if (cancelled) {
        return;
      }
      setProviderModelsPending(true);
      setProviderModels(null);
      setProviderModelsError(null);
      void fetchProviderModels(form.provider_id)
        .then((payload) => {
          if (cancelled) {
            return;
          }
          setProviderModels(payload);
        })
        .catch((err) => {
          if (cancelled) {
            return;
          }
          setProviderModels(null);
          setProviderModelsError((err as Error).message);
        })
        .finally(() => {
          if (!cancelled) {
            setProviderModelsPending(false);
          }
        });
    });

    return () => {
      cancelled = true;
    };
  }, [form.provider_id]);

  const discoveryMessage =
    providerModelsError ??
    providerModels?.error?.message ??
    (providerModels?.manual_entry_required
      ? msg("settings.manualModelEntryIsRequiredForThis")
      : null);

  return {
    providerModelsPending,
    discoveryMessage,
    discoveredModelsAvailable,
    modelOptions,
    reasoningEffortOptions,
    reasoningModes,
  };
}

function hasUnchangedReasoningTarget(
  selectedProvider: ProviderView | undefined,
  profile: ModelProfileView | undefined,
  form: FormState,
) {
  return (
    selectedProvider?.kind === "openai" &&
    Boolean(profile?.reasoning_mode) &&
    form.provider_id === profile?.provider_id &&
    form.model.trim() === (profile?.model ?? "").trim()
  );
}

export function ModelProfileModal({
  profile,
  providers,
  options,
  onSave,
  onClose,
}: Props) {
  const { t: msg } = useTranslation("ui");
  const isEdit = !!profile;
  const [form, setForm] = useState<FormState>(() =>
    initForm(profile, providers),
  );
  // Not editable here: keep a saved value while its provider is unchanged.
  const subAgentModel =
    form.provider_id === profile?.provider_id
      ? (profile.sub_agent_model ?? "")
      : "";
  const [isPending, setIsPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const {
    providerModelsPending,
    discoveryMessage,
    discoveredModelsAvailable,
    modelOptions,
    reasoningEffortOptions,
    reasoningModes,
  } = useModelDiscovery(form, subAgentModel, options);

  function set(updates: Partial<FormState>) {
    setForm((prev) => ({ ...prev, ...updates }));
  }

  function toggleToolName(name: ToolName, checked: boolean) {
    setForm((prev) => {
      const selected = new Set(prev.allowed_tools);
      if (checked) {
        selected.add(name);
      } else {
        selected.delete(name);
      }
      return {
        ...prev,
        allowed_tools: TOOL_VISIBILITY_OPTIONS.filter((item) =>
          selected.has(item.id),
        ).map((item) => item.id),
      };
    });
  }

  const selectedProvider = providers.find((p) => p.id === form.provider_id);
  const kindMeta = selectedProvider
    ? options.provider_metadata[selectedProvider.kind]
    : null;
  const reasoningModeAvailable =
    selectedProvider?.kind === "openai" && reasoningModes.length > 0;
  const reasoningModeTargetUnchanged = hasUnchangedReasoningTarget(
    selectedProvider,
    profile,
    form,
  );

  function providerKindLabel(providerKind: string): string {
    return options.provider_metadata[providerKind]?.label ?? providerKind;
  }

  function handleProviderChange(newProviderId: string) {
    const newProvider = providers.find((p) => p.id === newProviderId);
    const newMeta = newProvider
      ? options.provider_metadata[newProvider.kind]
      : null;
    const updates: Partial<FormState> = { provider_id: newProviderId };
    if (!newMeta?.supports_service_tier) {
      updates.service_tier = "";
    }
    if (newProvider?.kind !== "openai") {
      updates.reasoning_mode = "";
    }
    if (!summaryOptions(newProvider).some((choice) => choice === form.reasoning_summary)) {
      updates.reasoning_summary = "auto";
    }
    set(updates);
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setIsPending(true);
    setError(null);

    const payload: ProfilePayload = {
      name: form.name.trim(),
      provider_id: form.provider_id,
      model: form.model.trim() || null,
      sub_agent_model: subAgentModel || null,
      reasoning_effort: form.reasoning_effort.trim() || null,
      reasoning_summary:
        form.reasoning_summary !== "auto" && summaryOptions(selectedProvider).some((choice) => choice === form.reasoning_summary)
          ? form.reasoning_summary
          : null,
      reasoning_mode:
        reasoningModeAvailable || reasoningModeTargetUnchanged
        ? form.reasoning_mode || null
        : null,
      max_tokens: toInt(form.max_tokens),
      service_tier: kindMeta?.supports_service_tier
        ? form.service_tier || null
        : null,
      allowed_tools: serializeToolNames(form.allowed_tools),
      max_tool_workers: toInt(form.max_tool_workers),
      max_retries: toInt(form.max_retries),
      compact_threshold: toInt(form.compact_threshold),
    };

    try {
      await onSave(payload);
    } catch (err) {
      setError((err as Error).message);
      setIsPending(false);
    }
  }

  return (
    <FormDialog
      open
      onOpenChange={(open) => {
        if (!open && !isPending) onClose();
      }}
      title={isEdit ? msg("settings.editProfile") : msg("settings.addProfile")}
      onSubmit={(event) => {
        void handleSubmit(event);
      }}
      isPending={isPending}
      error={error}
      primaryAction={{
        label: isEdit ? msg("settings.saveChanges") : msg("settings.addProfile"),
        pendingLabel: msg("common.saving"),
        disabled: providers.length === 0,
      }}
      onCancel={onClose}
    >
            <FieldGroup>
              <Field>
                <FieldLabel>{msg("common.name")}</FieldLabel>
                <Input
                  name="profile-name"
                  data-settings-input
                  value={form.name}
                  onChange={(e) => set({ name: e.target.value })}
                  required
                  autoFocus
                  placeholder={msg("settings.eGGPT4oProduction")}
                />
              </Field>

              <Field>
                <FieldLabel>{msg("common.provider")}</FieldLabel>
                <Select
                  value={toSelectValue(form.provider_id)}
                  onValueChange={(value) =>
                    handleProviderChange(fromSelectValue(value))
                  }
                >
                  <SelectTrigger
                    aria-label={msg("common.provider")}
                    data-settings-select
                  >
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                  {providers.length === 0 && (
                    <SelectItem value={EMPTY_SELECT_VALUE} disabled>
                      {msg("settings.noModelCapableProvidersConfigured")}
                    </SelectItem>
                  )}
                  {providers.map((p) => (
                    <SelectItem key={p.id} value={p.id}>
                      {p.name} ({providerKindLabel(p.kind)})
                    </SelectItem>
                  ))}
                  </SelectContent>
                </Select>
              </Field>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <ValueControl
                  label={msg("common.model")}
                  name="model"
                  value={form.model}
                  placeholder={
                    selectedProvider?.kind === "azure"
                      ? msg("settings.azureDeploymentName")
                      : (kindMeta?.default_model ?? msg("settings.providerDefault"))
                  }
                  options={modelOptions}
                  onChange={(value) => set({ model: value })}
                  selectAvailable={discoveredModelsAvailable}
                />
                <ValueControl
                  label={msg("settings.reasoningEffort")}
                  name="reasoning-effort"
                  value={form.reasoning_effort}
                  options={reasoningEffortOptions}
                  onChange={(value) => set({ reasoning_effort: value })}
                />
              </div>

              {(providerModelsPending || discoveryMessage) && (
                <Alert
                  variant={discoveryMessage ? "destructive" : "default"}
                >
                  <AlertDescription>
                    {providerModelsPending
                      ? msg("settings.loadingAvailableModels")
                      : discoveryMessage}
                  </AlertDescription>
                </Alert>
              )}

              <Collapsible>
                <CollapsibleTrigger asChild>
                  <Button type="button" variant="ghost" size="sm" className="group">
                    <ChevronRightIcon
                      data-icon="inline-start"
                      className="transition-transform group-data-[state=open]:rotate-90 motion-reduce:transition-none"
                      aria-hidden="true"
                    />
                    {msg("settings.advanced")}
                  </Button>
                </CollapsibleTrigger>
                <CollapsibleContent className="mt-4">
                  <FieldGroup>
                    <Field>
                      <FieldLabel htmlFor="profile-max-tokens">
                        {msg("settings.maxTokens")}
                      </FieldLabel>
                      <Input
                        id="profile-max-tokens"
                        name="max-tokens"
                        data-settings-input
                        type="number"
                        min="0"
                        value={form.max_tokens}
                        onChange={(e) => set({ max_tokens: e.target.value })}
                        placeholder={msg("settings.providerDefault")}
                      />
                    </Field>

                    <ReasoningSummaryField
                      provider={selectedProvider}
                      value={form.reasoning_summary}
                      onChange={(reasoning_summary) => set({ reasoning_summary })}
                    />

                    {reasoningModeAvailable && (
                      <Field>
                        <div className="flex items-center gap-1">
                          <FieldLabel>{msg("settings.reasoningMode")}</FieldLabel>
                          <FieldHint label={msg("settings.reasoningMode")}>
                            {msg("settings.proCanTakeLongerAndUseMore")}
                          </FieldHint>
                        </div>
                        <Select
                          value={toSelectValue(form.reasoning_mode)}
                          onValueChange={(value) =>
                            set({ reasoning_mode: fromSelectValue(value) })
                          }
                        >
                          <SelectTrigger
                            aria-label={msg("settings.reasoningMode")}
                            data-settings-select
                          >
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value={EMPTY_SELECT_VALUE}>
                              {msg("settings.providerDefault")}
                            </SelectItem>
                            {reasoningModes.map((mode) => (
                              <SelectItem key={mode} value={mode}>
                                {mode}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      </Field>
                    )}

                    {kindMeta?.supports_service_tier && (
                      <Field>
                        <FieldLabel>{msg("settings.serviceTier")}</FieldLabel>
                        <Select
                          value={toSelectValue(form.service_tier)}
                          onValueChange={(value) =>
                            set({ service_tier: fromSelectValue(value) })
                          }
                        >
                          <SelectTrigger
                            aria-label={msg("settings.serviceTier")}
                            data-settings-select
                          >
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value={EMPTY_SELECT_VALUE}>
                              {msg("settings.providerDefault")}
                            </SelectItem>
                          {options.openai_service_tiers.map((t) => (
                            <SelectItem key={t} value={t}>
                              {t}
                            </SelectItem>
                          ))}
                          </SelectContent>
                        </Select>
                      </Field>
                    )}

                    <FieldSet>
                      <div className="flex items-center gap-1">
                        <FieldLegend className="mb-0">{msg("settings.toolVisibility")}</FieldLegend>
                        <FieldHint label={msg("settings.toolVisibility")}>
                          {msg("settings.builtInToolsTheAgentCanUse")}
                        </FieldHint>
                      </div>
                      <FieldGroup>
                        {TOOL_VISIBILITY_OPTIONS.map((tool) => (
                          <Field key={tool.id} orientation="horizontal">
                            <FieldContent>
                              <FieldLabel htmlFor={`profile-tool-${tool.id}`}>
                                {tool.id}
                              </FieldLabel>
                              <FieldDescription>{tool.description}</FieldDescription>
                            </FieldContent>
                            <Switch
                              id={`profile-tool-${tool.id}`}
                              checked={form.allowed_tools.includes(tool.id)}
                              onCheckedChange={(checked) =>
                                toggleToolName(tool.id, checked)
                              }
                            />
                          </Field>
                        ))}
                      </FieldGroup>
                    </FieldSet>

                    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                      <Field>
                        <FieldLabel>{msg("settings.maxToolWorkers")}</FieldLabel>
                        <Input
                          name="max-tool-workers"
                          data-settings-input
                          type="number"
                          min="0"
                          value={form.max_tool_workers}
                          onChange={(e) => set({ max_tool_workers: e.target.value })}
                          placeholder={msg("settings.default")}
                        />
                      </Field>
                      <Field>
                        <FieldLabel>{msg("settings.maxRetries")}</FieldLabel>
                        <Input
                          name="max-retries"
                          data-settings-input
                          type="number"
                          min="0"
                          value={form.max_retries}
                          onChange={(e) => set({ max_retries: e.target.value })}
                          placeholder={msg("settings.default")}
                        />
                      </Field>
                    </div>

                    <Field>
                      <div className="flex items-center gap-1">
                        <FieldLabel>{msg("settings.compactThreshold")}</FieldLabel>
                        <FieldHint label={msg("settings.compactThreshold")}>
                          {msg("settings.tokenCountAtWhichOlderContextIs")}
                        </FieldHint>
                      </div>
                      <Input
                        name="compact-threshold"
                        data-settings-input
                        type="number"
                        min="0"
                        value={form.compact_threshold}
                        onChange={(e) => set({ compact_threshold: e.target.value })}
                        placeholder={msg("settings.n80OfTheContextWindow")}
                      />
                    </Field>
                  </FieldGroup>
                </CollapsibleContent>
              </Collapsible>
            </FieldGroup>
    </FormDialog>
  );
}
