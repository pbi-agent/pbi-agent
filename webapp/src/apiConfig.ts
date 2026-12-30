import type {
  AgentInstallRequest,
  ApiJsonRequestBodies,
  ApiResponse,
  CommandInstallRequest,
  KitInstallRequest,
  SkillInstallRequest,
} from "./api-types.generated";
import type {
  AgentCandidatesPayload,
  AgentInstallPayload,
  AgentListPayload,
  ChannelListPayload,
  HookListPayload,
  CommandCandidatesPayload,
  CommandInstallPayload,
  CommandListPayload,
  ComputerConfig,
  ConfigBootstrapPayload,
  UserProfile,
  MaintenanceConfig,
  ModelProfileView,
  ProviderAuthFlowResponse,
  ProviderAuthLogoutResponse,
  ProviderAuthResponse,
  ProviderModelListPayload,
  ProviderUsageLimitsResponse,
  ProviderView,
  SkillCandidatesPayload,
  SkillInstallPayload,
  SkillListPayload,
  TelegramChannelUpdatePayload,
  LocalSttStatus,
} from "./types";
import { apiRequest, jsonBody, pathFor, requestJson } from "./apiTransport";

type ProviderResponsePayload = { provider: ProviderView; config_revision: string };
type ModelProfileResponsePayload = {
  model_profile: ModelProfileView;
  config_revision: string;
};
type ActiveModelProfileResponsePayload = {
  active_profile_id: string | null;
  config_revision: string;
};
type SttProviderResponsePayload = ApiResponse<"PUT /api/config/stt-provider">;
type PromptEnhancementProfileResponsePayload =
  ApiResponse<"PUT /api/config/prompt-enhancement-profile">;
type SttTranscriptionResponsePayload = ApiResponse<"POST /api/stt/transcribe">;
type MaintenanceConfigResponsePayload = {
  maintenance: MaintenanceConfig;
  config_revision: string;
};
type UserProfileResponsePayload = ApiResponse<"PUT /api/config/profile">;
type TelegramChannelUpdateRequest =
  ApiJsonRequestBodies["PUT /api/channels/telegram"];

export async function fetchConfigBootstrap(): Promise<ConfigBootstrapPayload> {
  return apiRequest<"GET /api/config/bootstrap", ConfigBootstrapPayload>(
    "GET /api/config/bootstrap",
    "/api/config/bootstrap",
  );
}

export async function fetchHooks(): Promise<HookListPayload> {
  return apiRequest<"GET /api/hooks", HookListPayload>(
    "GET /api/hooks",
    "/api/hooks",
  );
}

export async function fetchChannels(): Promise<ChannelListPayload> {
  return apiRequest<"GET /api/channels", ChannelListPayload>(
    "GET /api/channels",
    "/api/channels",
  );
}

export async function updateTelegramChannel(
  payload: TelegramChannelUpdatePayload,
): Promise<ChannelListPayload> {
  return apiRequest<"PUT /api/channels/telegram", ChannelListPayload>(
    "PUT /api/channels/telegram",
    "/api/channels/telegram",
    {
      method: "PUT",
      body: jsonBody(
        "PUT /api/channels/telegram",
        payload satisfies TelegramChannelUpdateRequest,
      ),
    },
  );
}

export async function restartTelegramChannel(): Promise<ChannelListPayload> {
  return apiRequest<
    "POST /api/channels/telegram/restart",
    ChannelListPayload
  >(
    "POST /api/channels/telegram/restart",
    "/api/channels/telegram/restart",
    {
      method: "POST",
    },
  );
}

export async function trustHook(key: string): Promise<HookListPayload> {
  return apiRequest<"POST /api/hooks/trust", HookListPayload>(
    "POST /api/hooks/trust",
    "/api/hooks/trust",
    { method: "POST", body: jsonBody("POST /api/hooks/trust", { key }) },
  );
}

export async function enableHook(key: string): Promise<HookListPayload> {
  return apiRequest<"POST /api/hooks/enable", HookListPayload>(
    "POST /api/hooks/enable",
    "/api/hooks/enable",
    { method: "POST", body: jsonBody("POST /api/hooks/enable", { key }) },
  );
}

export async function disableHook(key: string): Promise<HookListPayload> {
  return apiRequest<"POST /api/hooks/disable", HookListPayload>(
    "POST /api/hooks/disable",
    "/api/hooks/disable",
    { method: "POST", body: jsonBody("POST /api/hooks/disable", { key }) },
  );
}

export async function fetchCommands(): Promise<CommandListPayload> {
  return apiRequest<"GET /api/config/commands", CommandListPayload>(
    "GET /api/config/commands",
    "/api/config/commands",
  );
}

export async function fetchCommandCandidates(
  source?: string | null,
): Promise<CommandCandidatesPayload> {
  return apiRequest<
    "POST /api/config/commands/candidates",
    CommandCandidatesPayload
  >("POST /api/config/commands/candidates", "/api/config/commands/candidates", {
    method: "POST",
    body: jsonBody(
      "POST /api/config/commands/candidates",
      source === undefined ? {} : { source },
    ),
  });
}

export async function installCommand(
  payload: CommandInstallRequest,
): Promise<CommandInstallPayload> {
  return apiRequest<
    "POST /api/config/commands/install",
    CommandInstallPayload
  >("POST /api/config/commands/install", "/api/config/commands/install", {
    method: "POST",
    body: jsonBody("POST /api/config/commands/install", payload),
  });
}

export function fetchKits() {
  return apiRequest("GET /api/config/kits", "/api/config/kits");
}

export function installKit(payload: KitInstallRequest) {
  return apiRequest("POST /api/config/kits/install", "/api/config/kits/install", {
    method: "POST",
    body: jsonBody("POST /api/config/kits/install", payload),
  });
}

export async function fetchSkills(): Promise<SkillListPayload> {
  return apiRequest<"GET /api/config/skills", SkillListPayload>(
    "GET /api/config/skills",
    "/api/config/skills",
  );
}

export async function fetchSkillCandidates(
  source?: string | null,
): Promise<SkillCandidatesPayload> {
  return apiRequest<
    "POST /api/config/skills/candidates",
    SkillCandidatesPayload
  >("POST /api/config/skills/candidates", "/api/config/skills/candidates", {
    method: "POST",
    body: jsonBody(
      "POST /api/config/skills/candidates",
      source === undefined ? {} : { source },
    ),
  });
}

export async function installSkill(
  payload: SkillInstallRequest,
): Promise<SkillInstallPayload> {
  return apiRequest<
    "POST /api/config/skills/install",
    SkillInstallPayload
  >("POST /api/config/skills/install", "/api/config/skills/install", {
    method: "POST",
    body: jsonBody("POST /api/config/skills/install", payload),
  });
}

export async function setSkillEnabled(
  skillName: string,
  enabled: boolean,
): Promise<SkillListPayload> {
  return requestJson<SkillListPayload>(
    `/api/config/skills/${encodeURIComponent(skillName)}/enabled`,
    {
      method: "POST",
      body: JSON.stringify({ enabled }),
    },
  );
}

export async function setAllSkillsEnabled(
  enabled: boolean,
): Promise<SkillListPayload> {
  return requestJson<SkillListPayload>("/api/config/skills/enabled", {
    method: "POST",
    body: JSON.stringify({ enabled }),
  });
}

export async function fetchAgents(): Promise<AgentListPayload> {
  return apiRequest<"GET /api/config/agents", AgentListPayload>(
    "GET /api/config/agents",
    "/api/config/agents",
  );
}

export async function fetchAgentCandidates(
  source?: string | null,
): Promise<AgentCandidatesPayload> {
  return apiRequest<
    "POST /api/config/agents/candidates",
    AgentCandidatesPayload
  >("POST /api/config/agents/candidates", "/api/config/agents/candidates", {
    method: "POST",
    body: jsonBody(
      "POST /api/config/agents/candidates",
      source === undefined ? {} : { source },
    ),
  });
}

export async function installAgent(
  payload: AgentInstallRequest,
): Promise<AgentInstallPayload> {
  return apiRequest<
    "POST /api/config/agents/install",
    AgentInstallPayload
  >("POST /api/config/agents/install", "/api/config/agents/install", {
    method: "POST",
    body: jsonBody("POST /api/config/agents/install", payload),
  });
}

export async function setAgentEnabled(
  agentName: string,
  enabled: boolean,
): Promise<AgentListPayload> {
  return requestJson<AgentListPayload>(
    `/api/config/agents/${encodeURIComponent(agentName)}/enabled`,
    {
      method: "POST",
      body: JSON.stringify({ enabled }),
    },
  );
}

export async function setAllAgentsEnabled(
  enabled: boolean,
): Promise<AgentListPayload> {
  return requestJson<AgentListPayload>("/api/config/agents/enabled", {
    method: "POST",
    body: JSON.stringify({ enabled }),
  });
}

export async function createProvider(
  payload: {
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
  },
  configRevision: string,
): Promise<{ provider: ProviderView; config_revision: string }> {
  return apiRequest<
    "POST /api/config/providers",
    ProviderResponsePayload
  >(
    "POST /api/config/providers",
    "/api/config/providers",
    {
      method: "POST",
      headers: { "If-Match": configRevision },
      body: jsonBody("POST /api/config/providers", payload),
    },
  );
}

export async function updateProvider(
  providerId: string,
  payload: Partial<{
    name: string | null;
    kind: string | null;
    auth_mode: string | null;
    api_key: string | null;
    api_key_env: string | null;
    responses_url: string | null;
    generic_api_url: string | null;
    google_cloud_project: string | null;
    google_cloud_location: string | null;
  }>,
  configRevision: string,
): Promise<{ provider: ProviderView; config_revision: string }> {
  return apiRequest<
    "PATCH /api/config/providers/{provider_id}",
    ProviderResponsePayload
  >(
    "PATCH /api/config/providers/{provider_id}",
    pathFor("PATCH /api/config/providers/{provider_id}", {
      provider_id: providerId,
    }),
    {
      method: "PATCH",
      headers: { "If-Match": configRevision },
      body: jsonBody("PATCH /api/config/providers/{provider_id}", payload),
    },
  );
}

export async function deleteProvider(
  providerId: string,
  configRevision: string,
): Promise<void> {
  await apiRequest<"DELETE /api/config/providers/{provider_id}">(
    "DELETE /api/config/providers/{provider_id}",
    pathFor("DELETE /api/config/providers/{provider_id}", {
      provider_id: providerId,
    }),
    {
      method: "DELETE",
      headers: { "If-Match": configRevision },
    },
  );
}

export async function fetchProviderModels(
  providerId: string,
): Promise<ProviderModelListPayload> {
  return apiRequest<
    "GET /api/config/providers/{provider_id}/models",
    ProviderModelListPayload
  >(
    "GET /api/config/providers/{provider_id}/models",
    pathFor("GET /api/config/providers/{provider_id}/models", {
      provider_id: providerId,
    }),
  );
}

export async function fetchProviderAuthStatus(
  providerId: string,
): Promise<ProviderAuthResponse> {
  return apiRequest<
    "GET /api/provider-auth/{provider_id}",
    ProviderAuthResponse
  >(
    "GET /api/provider-auth/{provider_id}",
    pathFor("GET /api/provider-auth/{provider_id}", {
      provider_id: providerId,
    }),
  );
}

export async function startProviderAuthFlow(
  providerId: string,
  method: "browser" | "device",
): Promise<ProviderAuthFlowResponse> {
  return apiRequest<
    "POST /api/provider-auth/{provider_id}/flows",
    ProviderAuthFlowResponse
  >(
    "POST /api/provider-auth/{provider_id}/flows",
    pathFor("POST /api/provider-auth/{provider_id}/flows", {
      provider_id: providerId,
    }),
    {
      method: "POST",
      body: jsonBody("POST /api/provider-auth/{provider_id}/flows", { method }),
    },
  );
}

export async function fetchProviderAuthFlow(
  providerId: string,
  flowId: string,
): Promise<ProviderAuthFlowResponse> {
  return apiRequest<
    "GET /api/provider-auth/{provider_id}/flows/{flow_id}",
    ProviderAuthFlowResponse
  >(
    "GET /api/provider-auth/{provider_id}/flows/{flow_id}",
    pathFor("GET /api/provider-auth/{provider_id}/flows/{flow_id}", {
      provider_id: providerId,
      flow_id: flowId,
    }),
  );
}

export async function pollProviderAuthFlow(
  providerId: string,
  flowId: string,
): Promise<ProviderAuthFlowResponse> {
  return apiRequest<
    "POST /api/provider-auth/{provider_id}/flows/{flow_id}/poll",
    ProviderAuthFlowResponse
  >(
    "POST /api/provider-auth/{provider_id}/flows/{flow_id}/poll",
    pathFor("POST /api/provider-auth/{provider_id}/flows/{flow_id}/poll", {
      provider_id: providerId,
      flow_id: flowId,
    }),
    { method: "POST" },
  );
}

export async function refreshProviderAuth(
  providerId: string,
): Promise<ProviderAuthResponse> {
  return apiRequest<
    "POST /api/provider-auth/{provider_id}/refresh",
    ProviderAuthResponse
  >(
    "POST /api/provider-auth/{provider_id}/refresh",
    pathFor("POST /api/provider-auth/{provider_id}/refresh", {
      provider_id: providerId,
    }),
    { method: "POST" },
  );
}

export async function logoutProviderAuth(
  providerId: string,
): Promise<ProviderAuthLogoutResponse> {
  return apiRequest<
    "DELETE /api/provider-auth/{provider_id}",
    ProviderAuthLogoutResponse
  >(
    "DELETE /api/provider-auth/{provider_id}",
    pathFor("DELETE /api/provider-auth/{provider_id}", {
      provider_id: providerId,
    }),
    { method: "DELETE" },
  );
}

export async function fetchProviderUsageLimits(
  providerId: string,
): Promise<ProviderUsageLimitsResponse> {
  return apiRequest<
    "GET /api/provider-auth/{provider_id}/usage-limits",
    ProviderUsageLimitsResponse
  >(
    "GET /api/provider-auth/{provider_id}/usage-limits",
    pathFor("GET /api/provider-auth/{provider_id}/usage-limits", {
      provider_id: providerId,
    }),
  );
}

export async function createModelProfile(
  payload: {
    id?: string | null;
    name: string;
    provider_id: string;
    model?: string | null;
    sub_agent_model?: string | null;
    reasoning_effort?: string | null;
    reasoning_mode?: string | null;
    reasoning_summary?: string | null;
    max_tokens?: number | null;
    service_tier?: string | null;
    allowed_tools?: string[] | null;
    max_tool_workers?: number | null;
    max_retries?: number | null;
    compact_threshold?: number | null;
    compact_tail_turns?: number | null;
    compact_preserve_recent_tokens?: number | null;
    compact_tool_output_max_chars?: number | null;
  },
  configRevision: string,
): Promise<{ model_profile: ModelProfileView; config_revision: string }> {
  return apiRequest<
    "POST /api/config/model-profiles",
    ModelProfileResponsePayload
  >(
    "POST /api/config/model-profiles",
    "/api/config/model-profiles",
    {
      method: "POST",
      headers: { "If-Match": configRevision },
      body: jsonBody("POST /api/config/model-profiles", payload),
    },
  );
}

export async function updateModelProfile(
  modelProfileId: string,
  payload: Partial<{
    name: string | null;
    provider_id: string | null;
    model: string | null;
    sub_agent_model: string | null;
    reasoning_effort: string | null;
    reasoning_mode: string | null;
    reasoning_summary: string | null;
    max_tokens: number | null;
    service_tier: string | null;
    allowed_tools: string[] | null;
    max_tool_workers: number | null;
    max_retries: number | null;
    compact_threshold: number | null;
    compact_tail_turns: number | null;
    compact_preserve_recent_tokens: number | null;
    compact_tool_output_max_chars: number | null;
  }>,
  configRevision: string,
): Promise<{ model_profile: ModelProfileView; config_revision: string }> {
  return apiRequest<
    "PATCH /api/config/model-profiles/{profile_id}",
    ModelProfileResponsePayload
  >(
    "PATCH /api/config/model-profiles/{profile_id}",
    pathFor("PATCH /api/config/model-profiles/{profile_id}", {
      profile_id: modelProfileId,
    }),
    {
      method: "PATCH",
      headers: { "If-Match": configRevision },
      body: jsonBody(
        "PATCH /api/config/model-profiles/{profile_id}",
        payload,
      ),
    },
  );
}

export async function deleteModelProfile(
  modelProfileId: string,
  configRevision: string,
): Promise<void> {
  await apiRequest<"DELETE /api/config/model-profiles/{profile_id}">(
    "DELETE /api/config/model-profiles/{profile_id}",
    pathFor("DELETE /api/config/model-profiles/{profile_id}", {
      profile_id: modelProfileId,
    }),
    {
      method: "DELETE",
      headers: { "If-Match": configRevision },
    },
  );
}

export async function setActiveModelProfile(
  modelProfileId: string | null,
  configRevision: string,
): Promise<{ active_profile_id: string | null; config_revision: string }> {
  return apiRequest<
    "PUT /api/config/active-model-profile",
    ActiveModelProfileResponsePayload
  >(
    "PUT /api/config/active-model-profile",
    "/api/config/active-model-profile",
    {
      method: "PUT",
      headers: { "If-Match": configRevision },
      body: jsonBody("PUT /api/config/active-model-profile", {
        profile_id: modelProfileId,
      }),
    },
  );
}

export async function setSttProvider(
  providerId: string | null,
  configRevision: string,
): Promise<SttProviderResponsePayload> {
  const payload: ApiJsonRequestBodies["PUT /api/config/stt-provider"] = {
    provider_id: providerId,
  };
  return apiRequest<"PUT /api/config/stt-provider", SttProviderResponsePayload>(
    "PUT /api/config/stt-provider",
    "/api/config/stt-provider",
    {
      method: "PUT",
      headers: { "If-Match": configRevision },
      body: jsonBody("PUT /api/config/stt-provider", payload),
    },
  );
}

export async function setPromptEnhancementProfile(
  profileId: string | null,
  configRevision: string,
): Promise<PromptEnhancementProfileResponsePayload> {
  const payload: ApiJsonRequestBodies["PUT /api/config/prompt-enhancement-profile"] = {
    profile_id: profileId,
  };
  return apiRequest<
    "PUT /api/config/prompt-enhancement-profile",
    PromptEnhancementProfileResponsePayload
  >(
    "PUT /api/config/prompt-enhancement-profile",
    "/api/config/prompt-enhancement-profile",
    {
      method: "PUT",
      headers: { "If-Match": configRevision },
      body: jsonBody("PUT /api/config/prompt-enhancement-profile", payload),
    },
  );
}

/** Without a profile, the model of the chat writes the messages. */
export async function setCommitMessages(
  enabled: boolean,
  profileId: string | null,
  configRevision: string,
): Promise<ApiResponse<"PUT /api/config/commit-messages">> {
  return apiRequest("PUT /api/config/commit-messages", "/api/config/commit-messages", {
    method: "PUT",
    headers: { "If-Match": configRevision },
    body: jsonBody("PUT /api/config/commit-messages", {
      write_commit_messages: enabled,
      commit_message_profile_id: profileId,
    }),
  });
}

export function setTitleGeneration(
  settings: import("./api-types.generated").TitleConfigRequest,
  configRevision: string,
): Promise<ApiResponse<"PUT /api/config/titles">> {
  return apiRequest("PUT /api/config/titles", "/api/config/titles", {
    method: "PUT",
    headers: { "If-Match": configRevision },
    body: jsonBody("PUT /api/config/titles", settings),
  });
}

export function fetchTitleModelStatus(): Promise<ApiResponse<"GET /api/config/titles/local">> {
  return apiRequest("GET /api/config/titles/local", "/api/config/titles/local");
}

export function downloadTitleModel(): Promise<ApiResponse<"POST /api/config/titles/local/download">> {
  return apiRequest("POST /api/config/titles/local/download", "/api/config/titles/local/download", { method: "POST" });
}

export async function setNextPromptSuggestions(
  enabled: boolean,
  profileId: string | null,
  configRevision: string,
): Promise<ApiResponse<"PUT /api/config/next-prompt">> {
  return apiRequest("PUT /api/config/next-prompt", "/api/config/next-prompt", {
    method: "PUT",
    headers: { "If-Match": configRevision },
    body: jsonBody("PUT /api/config/next-prompt", {
      suggest_next_prompt: enabled,
      next_prompt_profile_id: profileId,
    }),
  });
}

export async function setNewSessions(
  inWorktree: boolean,
  configRevision: string,
): Promise<ApiResponse<"PUT /api/config/new-sessions">> {
  return apiRequest("PUT /api/config/new-sessions", "/api/config/new-sessions", {
    method: "PUT",
    headers: { "If-Match": configRevision },
    body: jsonBody("PUT /api/config/new-sessions", { new_sessions_in_worktree: inWorktree }),
  });
}

export async function fetchLocalSttStatus(): Promise<LocalSttStatus> {
  return apiRequest<"GET /api/stt/local", LocalSttStatus>(
    "GET /api/stt/local",
    "/api/stt/local",
  );
}

export async function startLocalSttDownload(): Promise<LocalSttStatus> {
  return apiRequest<"POST /api/stt/local/download", LocalSttStatus>(
    "POST /api/stt/local/download",
    "/api/stt/local/download",
    { method: "POST" },
  );
}

export async function transcribeSttAudio(
  file: File,
): Promise<SttTranscriptionResponsePayload> {
  const formData = new FormData();
  formData.append("file", file);
  return apiRequest<"POST /api/stt/transcribe", SttTranscriptionResponsePayload>(
    "POST /api/stt/transcribe",
    "/api/stt/transcribe",
    {
      method: "POST",
      body: formData,
    },
  );
}

export async function updateMaintenanceConfig(
  retentionDays: number,
  configRevision: string,
): Promise<{ maintenance: MaintenanceConfig; config_revision: string }> {
  return apiRequest<
    "PUT /api/config/maintenance",
    MaintenanceConfigResponsePayload
  >(
    "PUT /api/config/maintenance",
    "/api/config/maintenance",
    {
      method: "PUT",
      headers: { "If-Match": configRevision },
      body: jsonBody("PUT /api/config/maintenance", {
        retention_days: retentionDays,
      }),
    },
  );
}

export function updateComputerConfig(computer: ComputerConfig, configRevision: string) {
  return apiRequest("PUT /api/config/computer", "/api/config/computer", {
    method: "PUT",
    headers: { "If-Match": configRevision },
    body: jsonBody("PUT /api/config/computer", computer),
  });
}

export function fetchComputerStatus() {
  return apiRequest("GET /api/config/computer/status", "/api/config/computer/status");
}

/** Opens the system's own permission dialogs on the computer running pbi-agent. */
export function requestComputerPermissions() {
  return apiRequest(
    "POST /api/config/computer/permissions",
    "/api/config/computer/permissions",
    { method: "POST" },
  );
}

export async function updateUserProfile(
  profile: UserProfile,
  configRevision: string,
): Promise<UserProfileResponsePayload> {
  const payload: ApiJsonRequestBodies["PUT /api/config/profile"] = profile;
  return apiRequest<"PUT /api/config/profile", UserProfileResponsePayload>(
    "PUT /api/config/profile",
    "/api/config/profile",
    {
      method: "PUT",
      headers: { "If-Match": configRevision },
      body: jsonBody("PUT /api/config/profile", payload),
    },
  );
}

export function fetchPersonalMemory() {
  return apiRequest("GET /api/config/memory", "/api/config/memory");
}

export function changePersonalMemory(change: ApiJsonRequestBodies["POST /api/config/memory"]) {
  return apiRequest("POST /api/config/memory", "/api/config/memory", {
    method: "POST",
    body: jsonBody("POST /api/config/memory", change),
  });
}

export function fetchTodoSettings() {
  return apiRequest("GET /api/config/todo", "/api/config/todo");
}

export function changeTodoSettings(enabled: boolean) {
  return apiRequest("POST /api/config/todo", "/api/config/todo", {
    method: "POST",
    body: jsonBody("POST /api/config/todo", { enabled }),
  });
}

export function fetchKeepAwakeSettings() {
  return apiRequest("GET /api/config/keep-awake", "/api/config/keep-awake");
}

export function changeKeepAwakeSettings(enabled: boolean) {
  return apiRequest("POST /api/config/keep-awake", "/api/config/keep-awake", {
    method: "POST",
    body: jsonBody("POST /api/config/keep-awake", { enabled }),
  });
}
