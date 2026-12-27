import { useTranslation } from "react-i18next";
import type { UIMessage } from "@/i18n";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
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

interface FormState {
  name: string;
  id: string;
  provider_id: string;
  model: string;
  sub_agent_model: string;
  reasoning_effort: string;
  reasoning_mode: string;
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
      id: profile.id,
      provider_id: profile.provider_id,
      model: profile.model ?? "",
      sub_agent_model: profile.sub_agent_model ?? "",
      reasoning_effort: profile.reasoning_effort ?? "",
      reasoning_mode: profile.reasoning_mode ?? "",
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
    id: "",
    provider_id: providers?.[0]?.id ?? "",
    model: "",
    sub_agent_model: "",
    reasoning_effort: "",
    reasoning_mode: "",
    max_tokens: "",
    service_tier: "",
    allowed_tools: [...CORE_TOOLS],
    max_tool_workers: "",
    max_retries: "",
    compact_threshold: "",
  };
}

export type ProfilePayload = {
  id?: string | null;
  name: string;
  provider_id: string;
  model?: string | null;
  sub_agent_model?: string | null;
  reasoning_effort?: string | null;
  reasoning_mode?: string | null;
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

type ModelFieldMode = "select" | "custom";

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

function matchesKnownModel(
  value: string,
  providerModels: ProviderModelListPayload | null,
): boolean {
  const trimmed = value.trim();
  if (!trimmed || !providerModels) {
    return false;
  }
  return providerModels.models.some(
    (model) => model.id === trimmed || model.aliases.includes(trimmed),
  );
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

function preferredModelMode(
  value: string,
  providerModels: ProviderModelListPayload | null,
): ModelFieldMode {
  if (!value.trim()) {
    return "select";
  }
  return matchesKnownModel(value, providerModels) ? "select" : "custom";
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

function preferredValueMode(
  value: string,
  suggestedValues: string[],
): ModelFieldMode {
  const trimmed = value.trim();
  if (!trimmed || suggestedValues.includes(trimmed)) {
    return "select";
  }
  return "custom";
}

interface SelectOrCustomValueControlProps {
  label: string;
  name: string;
  value: string;
  placeholder: string;
  defaultOptionLabel?: string;
  mode: ModelFieldMode;
  setMode: (mode: ModelFieldMode) => void;
  options: Array<{ value: string; label: string }>;
  onChange: (value: string) => void;
  selectAvailable?: boolean;
  selectButtonLabel: string;
}

function SelectOrCustomValueControl({
  label,
  name,
  value,
  placeholder,
  defaultOptionLabel,
  mode,
  setMode,
  options,
  onChange,
  selectAvailable = true,
  selectButtonLabel,
}: SelectOrCustomValueControlProps) {
  const { t: msg } = useTranslation("ui");
  if (selectAvailable && mode === "select") {
    return (
      <>
        <FieldLabel>{label}</FieldLabel>
        <Select
          value={toSelectValue(value)}
          onValueChange={(nextValue) =>
            onChange(fromSelectValue(nextValue))
          }
        >
          <SelectTrigger aria-label={label} data-settings-select>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={EMPTY_SELECT_VALUE}>
              {defaultOptionLabel ?? msg("settings.providerDefault")}
            </SelectItem>
            {options.map((option) => (
              <SelectItem key={option.value} value={option.value}>
                {option.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => setMode("custom")}
        >
          {msg("settings.customValue")}
        </Button>
      </>
    );
  }

  return (
    <>
      <FieldLabel>{label}</FieldLabel>
      <Input
        name={name}
        data-settings-input
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder={placeholder}
      />
      {selectAvailable && (
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => setMode("select")}
        >
          {selectButtonLabel}
        </Button>
      )}
    </>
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

function useModelDiscovery(form: FormState, options: ConfigOptions) {
  const { t: msg } = useTranslation("ui");
  const [providerModels, setProviderModels] =
    useState<ProviderModelListPayload | null>(null);
  const [providerModelsPending, setProviderModelsPending] = useState(false);
  const [providerModelsError, setProviderModelsError] = useState<string | null>(
    null,
  );
  const [modelMode, setModelMode] = useState<ModelFieldMode>("custom");
  const [subAgentModelMode, setSubAgentModelMode] =
    useState<ModelFieldMode>("custom");
  const [reasoningEffortMode, setReasoningEffortMode] =
    useState<ModelFieldMode>(() =>
      preferredValueMode(form.reasoning_effort, options.reasoning_efforts),
    );
  const formRef = useRef(form);

  useEffect(() => {
    formRef.current = form;
  }, [form]);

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
  const subAgentModelOptions = useMemo(
    () => modelChoices(form.sub_agent_model, providerModels, msg),
    [form.sub_agent_model, providerModels, msg],
  );
  const reasoningEfforts = useMemo(
    () =>
      compatibleReasoningValuesForModels(
        form.model,
        form.sub_agent_model,
        providerModels,
        "supported_reasoning_efforts",
        options.reasoning_efforts,
      ),
    [
      form.model,
      form.sub_agent_model,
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
        form.sub_agent_model,
        providerModels,
        "supported_reasoning_modes",
        null,
      ),
    [form.model, form.sub_agent_model, providerModels],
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
          const currentForm = formRef.current;
          const nextDiscoveredModelsAvailable = Boolean(
            payload.discovery_supported &&
            !payload.error &&
            payload.models.length > 0,
          );
          setModelMode(
            nextDiscoveredModelsAvailable
              ? preferredModelMode(currentForm.model, payload)
              : "custom",
          );
          setSubAgentModelMode(
            nextDiscoveredModelsAvailable
              ? preferredModelMode(currentForm.sub_agent_model, payload)
              : "custom",
          );
          setReasoningEffortMode(
            preferredValueMode(
              currentForm.reasoning_effort,
              compatibleReasoningValuesForModels(
                currentForm.model,
                currentForm.sub_agent_model,
                payload,
                "supported_reasoning_efforts",
                options.reasoning_efforts,
              ),
            ),
          );
        })
        .catch((err) => {
          if (cancelled) {
            return;
          }
          setProviderModels(null);
          setProviderModelsError((err as Error).message);
          setModelMode("custom");
          setSubAgentModelMode("custom");
          setReasoningEffortMode(
            preferredValueMode(
              formRef.current.reasoning_effort,
              options.reasoning_efforts,
            ),
          );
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
  }, [form.provider_id, options.reasoning_efforts]);

  const discoveryMessage =
    providerModelsError ??
    providerModels?.error?.message ??
    (providerModels?.manual_entry_required
      ? msg("settings.manualModelEntryIsRequiredForThis")
      : null);

  return {
    modelMode,
    setModelMode,
    subAgentModelMode,
    setSubAgentModelMode,
    reasoningEffortMode,
    setReasoningEffortMode,
    providerModelsPending,
    discoveryMessage,
    discoveredModelsAvailable,
    modelOptions,
    subAgentModelOptions,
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
    form.model.trim() === (profile?.model ?? "").trim() &&
    form.sub_agent_model.trim() ===
      (profile?.sub_agent_model ?? "").trim()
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
  const [isPending, setIsPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const {
    modelMode,
    setModelMode,
    subAgentModelMode,
    setSubAgentModelMode,
    reasoningEffortMode,
    setReasoningEffortMode,
    providerModelsPending,
    discoveryMessage,
    discoveredModelsAvailable,
    modelOptions,
    subAgentModelOptions,
    reasoningEffortOptions,
    reasoningModes,
  } = useModelDiscovery(form, options);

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
      sub_agent_model: form.sub_agent_model.trim() || null,
      reasoning_effort: form.reasoning_effort.trim() || null,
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

    if (!isEdit && form.id.trim()) {
      payload.id = form.id.trim();
    }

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

              {!isEdit && (
                <Field>
                  <FieldLabel>{msg("settings.idOptional")}</FieldLabel>
                  <Input
                    name="profile-id"
                    data-settings-input
                    value={form.id}
                    onChange={(e) => set({ id: e.target.value })}
                    placeholder={msg("settings.autoGeneratedFromName")}
                  />
                </Field>
              )}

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
                <Field>
                  <SelectOrCustomValueControl
                    label={msg("common.model")}
                    name="model"
                    value={form.model}
                    placeholder={
                      selectedProvider?.kind === "azure"
                        ? msg("settings.azureDeploymentName")
                        : (kindMeta?.default_model ?? msg("settings.providerDefault"))
                    }
                    mode={modelMode}
                    setMode={setModelMode}
                    options={modelOptions}
                    onChange={(value) => set({ model: value })}
                    selectAvailable={discoveredModelsAvailable}
                    selectButtonLabel={msg("settings.chooseFromProvider")}
                  />
                </Field>
                <Field>
                  <SelectOrCustomValueControl
                    label={msg("settings.subAgentModel")}
                    name="sub-agent-model"
                    value={form.sub_agent_model}
                    placeholder={form.model.trim() || msg("settings.sameAsModel")}
                    defaultOptionLabel={msg("settings.profileMainModel")}
                    mode={subAgentModelMode}
                    setMode={setSubAgentModelMode}
                    options={subAgentModelOptions}
                    onChange={(value) => set({ sub_agent_model: value })}
                    selectAvailable={discoveredModelsAvailable}
                    selectButtonLabel={msg("settings.chooseFromProvider")}
                  />
                </Field>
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

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <Field>
                  <SelectOrCustomValueControl
                    label={msg("settings.reasoningEffort")}
                    name="reasoning-effort"
                    value={form.reasoning_effort}
                    placeholder={msg("settings.providerDefault")}
                    mode={reasoningEffortMode}
                    setMode={setReasoningEffortMode}
                    options={reasoningEffortOptions}
                    onChange={(value) => set({ reasoning_effort: value })}
                    selectButtonLabel={msg("settings.chooseSuggestedValue")}
                  />
                </Field>
                <Field>
                  <FieldLabel>{msg("settings.maxTokens")}</FieldLabel>
                  <Input
                    name="max-tokens"
                    data-settings-input
                    type="number"
                    min="0"
                    value={form.max_tokens}
                    onChange={(e) => set({ max_tokens: e.target.value })}
                    placeholder={msg("settings.providerDefault")}
                  />
                </Field>
              </div>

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
    </FormDialog>
  );
}
