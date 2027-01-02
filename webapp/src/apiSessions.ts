import type {
  ApiJsonRequestBodies,
  ApiResponse,
  CreateSessionRequest,
  LiveSessionInputRequest,
  LiveSessionShellCommandRequest,
  SessionWorktreeModel,
  SubmitQuestionResponseRequest,
  UpdateSessionRequest,
} from "./api-types.generated";
import type {
  AgentMentionSearchPayload,
  ExpandedSessionInput,
  FileMentionSearchPayload,
  WorkspaceFileChange,
  WorkspaceFileDiffPayload,
  WorkspaceFilePreviewPayload,
  WorkspaceFileTreePayload,
  ImageAttachment,
  SkillMentionSearchPayload,
  LiveSession,
  UserQuestionAnswer,
  MentionSuggestionSearchPayload,
  SessionDetailPayload,
  SessionRecord,
  SlashCommandItem,
  BackgroundTaskOutput,
} from "./types";
import { apiRequest, inFolder, jsonBody, pathFor, queryString, requestJson } from "./apiTransport";

type SessionListResponsePayload = { sessions: SessionRecord[] };
type SessionResponsePayload = { session: SessionRecord };
type LiveSessionResponsePayload = { session: LiveSession };
type FileMentionSearchResponsePayload = FileMentionSearchPayload;
type MentionSuggestionSearchResponsePayload = MentionSuggestionSearchPayload;
type WorkspaceFileTreeResponsePayload = WorkspaceFileTreePayload;
type WorkspaceFilePreviewResponsePayload = WorkspaceFilePreviewPayload;
type WorkspaceFileDiffResponsePayload = WorkspaceFileDiffPayload;
type SkillMentionSearchResponsePayload = SkillMentionSearchPayload;
type SlashCommandSearchResponsePayload = { items: SlashCommandItem[] };
type ImageUploadResponsePayload = { uploads: ImageAttachment[] };
type PromptEnhancementPayload = ApiJsonRequestBodies["POST /api/prompt/enhance"];
type PromptEnhancementResponsePayload = ApiResponse<"POST /api/prompt/enhance">;

export async function fetchSessions(options: {
  query?: string;
  scope?: "global";
  limit?: number;
  offset?: number;
  /** Also list what scheduled tasks did by themselves. */
  scheduled?: boolean;
  pinsFirst?: boolean;
} = {}): Promise<SessionRecord[]> {
  const query = options.query?.trim() ?? "";
  const params = queryString("GET /api/sessions", {
    q: query || undefined,
    scope: options.scope,
    limit: options.limit,
    offset: options.offset,
    scheduled: options.scheduled,
    pins_first: options.pinsFirst,
  });
  const result = await apiRequest<
    "GET /api/sessions",
    SessionListResponsePayload
  >("GET /api/sessions", `/api/sessions${params}`);
  return result.sessions;
}

export async function updateSession(
  sessionId: string,
  payload: UpdateSessionRequest,
  scope?: "global",
): Promise<SessionRecord> {
  const result = await apiRequest<
    "PATCH /api/sessions/{session_id}",
    SessionResponsePayload
  >(
    "PATCH /api/sessions/{session_id}",
    pathFor("PATCH /api/sessions/{session_id}", { session_id: sessionId })
      + queryString("PATCH /api/sessions/{session_id}", { scope }),
    {
      method: "PATCH",
      body: jsonBody("PATCH /api/sessions/{session_id}", payload),
    },
  );
  return result.session;
}

export async function forkSession(
  sessionId: string,
  /** Last message to copy. Without one, the whole session is copied. */
  messageId?: string,
  scope?: "global",
): Promise<SessionRecord> {
  const payload: ApiJsonRequestBodies["POST /api/sessions/{session_id}/fork"] = {
    message_id: messageId,
  };
  const result = await apiRequest<
    "POST /api/sessions/{session_id}/fork",
    SessionResponsePayload
  >(
    "POST /api/sessions/{session_id}/fork",
    pathFor("POST /api/sessions/{session_id}/fork", { session_id: sessionId })
      + queryString("POST /api/sessions/{session_id}/fork", { scope }),
    {
      method: "POST",
      body: jsonBody("POST /api/sessions/{session_id}/fork", payload),
    },
  );
  return result.session;
}

/** The worktree that goes away with a session, or null when there is none or others use it too. */
export async function fetchSessionWorktree(sessionId: string, scope?: "global"): Promise<SessionWorktreeModel | null> {
  const operation = "GET /api/sessions/{session_id}/worktree";
  const { worktree } = await apiRequest(
    operation,
    `${pathFor(operation, { session_id: sessionId })}${queryString(operation, { scope })}`,
  );
  return worktree;
}

export async function deleteSession(
  sessionId: string, { scope, discardFiles }: { scope?: "global"; discardFiles?: boolean } = {},
): Promise<void> {
  await apiRequest<"DELETE /api/sessions/{session_id}">(
    "DELETE /api/sessions/{session_id}",
    pathFor("DELETE /api/sessions/{session_id}", { session_id: sessionId })
      + queryString("DELETE /api/sessions/{session_id}", {
        scope, discard_worktree_files: discardFiles || undefined,
      }),
    { method: "DELETE" },
  );
}

export async function fetchSessionDetail(sessionId: string, scope?: "global"): Promise<SessionDetailPayload> {
  return apiRequest<"GET /api/sessions/{session_id}", SessionDetailPayload>(
    "GET /api/sessions/{session_id}",
    pathFor("GET /api/sessions/{session_id}", { session_id: sessionId })
      + queryString("GET /api/sessions/{session_id}", { scope }),
  );
}

export async function searchFileMentions(
  folder: string | null,
  query: string,
  limit = 8,
  options?: RequestInit & { exact?: boolean; refresh?: boolean },
): Promise<FileMentionSearchPayload> {
  const { exact, refresh, ...requestInit } = options ?? {};
  const params = queryString("GET /api/files/search", {
    q: query,
    limit,
    refresh: refresh || undefined,
    exact: exact || undefined,
    folder,
  });
  const result = await apiRequest<
    "GET /api/files/search",
    FileMentionSearchResponsePayload
  >(
    "GET /api/files/search",
    `/api/files/search${params}`,
    options ? requestInit : undefined,
  );
  return result;
}

export async function searchMentions(
  folder: string | null,
  query: string,
  limit = 8,
  options?: RequestInit & { refresh?: boolean },
): Promise<MentionSuggestionSearchPayload> {
  const { refresh, ...requestInit } = options ?? {};
  const params = queryString("GET /api/mentions/search", {
    q: query,
    limit,
    refresh: refresh || undefined,
    folder,
  });
  return apiRequest<
    "GET /api/mentions/search",
    MentionSuggestionSearchResponsePayload
  >(
    "GET /api/mentions/search",
    `/api/mentions/search${params}`,
    options ? requestInit : undefined,
  );
}

export async function fetchWorkspaceFileTree(folder: string | null): Promise<WorkspaceFileTreePayload> {
  return apiRequest<"GET /api/files/tree", WorkspaceFileTreeResponsePayload>(
    "GET /api/files/tree",
    `/api/files/tree${inFolder("GET /api/files/tree", folder)}`,
  );
}

export async function refreshWorkspaceFileTree(folder: string | null): Promise<WorkspaceFileTreePayload> {
  return apiRequest<"POST /api/files/tree/refresh", WorkspaceFileTreeResponsePayload>(
    "POST /api/files/tree/refresh",
    `/api/files/tree/refresh${inFolder("POST /api/files/tree/refresh", folder)}`,
    { method: "POST", body: "{}" },
  );
}

export async function fetchWorkspaceFilePreview(
  folder: string | null,
  path: string,
): Promise<WorkspaceFilePreviewPayload> {
  const params = queryString("GET /api/files/preview", { path, folder });
  return apiRequest<"GET /api/files/preview", WorkspaceFilePreviewResponsePayload>(
    "GET /api/files/preview",
    `/api/files/preview${params}`,
  );
}

/** The changes of one file together with its unchanged lines, unless the file is too large. */
export async function fetchWorkspaceFileDiff(
  folder: string | null,
  path: string,
): Promise<WorkspaceFileDiffPayload> {
  const params = queryString("GET /api/files/diff", { path, whole_file: true, folder });
  return apiRequest<"GET /api/files/diff", WorkspaceFileDiffResponsePayload>(
    "GET /api/files/diff",
    `/api/files/diff${params}`,
  );
}

export async function fetchWorkspaceFileChanges(folder: string | null): Promise<WorkspaceFileChange[]> {
  const { files } = await apiRequest<"GET /api/files/changes", { files: WorkspaceFileChange[] }>(
    "GET /api/files/changes",
    `/api/files/changes${inFolder("GET /api/files/changes", folder)}`,
  );
  return files;
}

export async function searchSkillMentions(
  query: string,
  limit = 8,
): Promise<SkillMentionSearchPayload> {
  const params = queryString("GET /api/skills/search", {
    q: query,
    limit,
  });
  return requestJson<SkillMentionSearchResponsePayload>(
    `/api/skills/search${params}`,
  );
}

export async function searchAgentMentions(
  query: string,
  limit = 8,
): Promise<AgentMentionSearchPayload> {
  const params = queryString("GET /api/agents/search", {
    q: query,
    limit,
  });
  return requestJson<AgentMentionSearchPayload>(
    `/api/agents/search${params}`,
  );
}

export async function searchSlashCommands(
  query: string,
  limit = 8,
): Promise<SlashCommandItem[]> {
  const params = queryString("GET /api/slash-commands/search", {
    q: query,
    limit,
  });
  const result = await apiRequest<
    "GET /api/slash-commands/search",
    SlashCommandSearchResponsePayload
  >(
    "GET /api/slash-commands/search",
    `/api/slash-commands/search${params}`,
  );
  return result.items;
}

export async function createLiveSession(
  payload: Partial<{
    live_session_id: string;
    session_id: string;
    resume_session_id: string;
    profile_id: string | null;
  }> = {},
): Promise<LiveSession> {
  const created = await createSession({
    profile_id: payload.profile_id ?? null,
  });
  const result = await apiRequest<
    "POST /api/sessions/{session_id}/runs",
    LiveSessionResponsePayload
  >(
    "POST /api/sessions/{session_id}/runs",
    pathFor("POST /api/sessions/{session_id}/runs", {
      session_id: created.session_id,
    }),
    {
      method: "POST",
      body: jsonBody("POST /api/sessions/{session_id}/runs", { text: "" }),
    },
  );
  return result.session;
}

export async function createSession(
  payload: CreateSessionRequest = {},
): Promise<SessionRecord> {
  const result = await apiRequest<"POST /api/sessions", SessionResponsePayload>(
    "POST /api/sessions",
    "/api/sessions",
    {
      method: "POST",
      body: jsonBody("POST /api/sessions", payload),
    },
  );
  return result.session;
}

export async function submitQuestionResponse(
  sessionId: string,
  payload: SubmitQuestionResponseRequest & { answers: UserQuestionAnswer[] },
): Promise<LiveSession> {
  const result = await apiRequest<
    "POST /api/sessions/{session_id}/question-response",
    LiveSessionResponsePayload
  >(
    "POST /api/sessions/{session_id}/question-response",
    pathFor("POST /api/sessions/{session_id}/question-response", {
      session_id: sessionId,
    }),
    {
      method: "POST",
      body: jsonBody(
        "POST /api/sessions/{session_id}/question-response",
        payload,
      ),
    },
  );
  return result.session;
}

export async function submitSessionQuestionResponse(
  sessionId: string,
  payload: SubmitQuestionResponseRequest & { answers: UserQuestionAnswer[] },
): Promise<LiveSession> {
  const result = await apiRequest<
    "POST /api/sessions/{session_id}/question-response",
    LiveSessionResponsePayload
  >(
    "POST /api/sessions/{session_id}/question-response",
    pathFor("POST /api/sessions/{session_id}/question-response", {
      session_id: sessionId,
    }),
    {
      method: "POST",
      body: jsonBody(
        "POST /api/sessions/{session_id}/question-response",
        payload,
      ),
    },
  );
  return result.session;
}

export type SessionInputPayload = LiveSessionInputRequest & {
  text: string;
  file_paths: string[];
  image_paths: string[];
  image_upload_ids: string[];
  profile_id?: string | null;
  interactive_mode?: boolean;
  include_tool_history?: boolean;
  follow_up_delivery?: "checkpoint" | "after_finish" | null;
};

export async function submitSessionInput(
  sessionId: string,
  payload: SessionInputPayload,
): Promise<LiveSession> {
  const result = await apiRequest<
    "POST /api/sessions/{session_id}/messages",
    LiveSessionResponsePayload
  >(
    "POST /api/sessions/{session_id}/messages",
    pathFor("POST /api/sessions/{session_id}/messages", {
      session_id: sessionId,
    }),
    {
      method: "POST",
      body: jsonBody("POST /api/sessions/{session_id}/messages", payload),
    },
  );
  return result.session;
}

export async function sendSessionMessage(
  sessionId: string,
  payload: SessionInputPayload,
): Promise<LiveSession> {
  const result = await apiRequest<
    "POST /api/sessions/{session_id}/messages",
    LiveSessionResponsePayload
  >(
    "POST /api/sessions/{session_id}/messages",
    pathFor("POST /api/sessions/{session_id}/messages", {
      session_id: sessionId,
    }),
    {
      method: "POST",
      body: jsonBody("POST /api/sessions/{session_id}/messages", payload),
    },
  );
  return result.session;
}

export async function runShellCommand(
  sessionId: string,
  payload: LiveSessionShellCommandRequest & { command: string },
): Promise<LiveSession> {
  const result = await apiRequest<
    "POST /api/sessions/{session_id}/shell-command",
    LiveSessionResponsePayload
  >(
    "POST /api/sessions/{session_id}/shell-command",
    pathFor("POST /api/sessions/{session_id}/shell-command", {
      session_id: sessionId,
    }),
    {
      method: "POST",
      body: jsonBody("POST /api/sessions/{session_id}/shell-command", payload),
    },
  );
  return result.session;
}

export async function sendQueuedFollowUp(
  sessionId: string,
  followUpId: string,
): Promise<LiveSession> {
  const result = await apiRequest<
    "POST /api/sessions/{session_id}/follow-ups/{follow_up_id}/send",
    LiveSessionResponsePayload
  >(
    "POST /api/sessions/{session_id}/follow-ups/{follow_up_id}/send",
    pathFor("POST /api/sessions/{session_id}/follow-ups/{follow_up_id}/send", {
      session_id: sessionId,
      follow_up_id: followUpId,
    }),
    { method: "POST" },
  );
  return result.session;
}

export async function cancelQueuedFollowUp(
  sessionId: string,
  followUpId: string,
): Promise<LiveSession> {
  const result = await apiRequest<
    "DELETE /api/sessions/{session_id}/follow-ups/{follow_up_id}",
    LiveSessionResponsePayload
  >(
    "DELETE /api/sessions/{session_id}/follow-ups/{follow_up_id}",
    pathFor("DELETE /api/sessions/{session_id}/follow-ups/{follow_up_id}", {
      session_id: sessionId,
      follow_up_id: followUpId,
    }),
    { method: "DELETE" },
  );
  return result.session;
}

export async function killBackgroundTask(
  sessionId: string,
  taskId: string,
): Promise<LiveSession> {
  const result = await apiRequest<
    "POST /api/sessions/{session_id}/background-tasks/{task_id}/kill",
    LiveSessionResponsePayload
  >(
    "POST /api/sessions/{session_id}/background-tasks/{task_id}/kill",
    pathFor("POST /api/sessions/{session_id}/background-tasks/{task_id}/kill", {
      session_id: sessionId,
      task_id: taskId,
    }),
    { method: "POST" },
  );
  return result.session;
}

export async function getBackgroundTaskOutput(
  sessionId: string,
  taskId: string,
): Promise<BackgroundTaskOutput> {
  const result = await apiRequest<
    "GET /api/sessions/{session_id}/background-tasks/{task_id}/output",
    { task: BackgroundTaskOutput }
  >(
    "GET /api/sessions/{session_id}/background-tasks/{task_id}/output",
    pathFor("GET /api/sessions/{session_id}/background-tasks/{task_id}/output", {
      session_id: sessionId,
      task_id: taskId,
    }),
  );
  return result.task;
}

export async function runSessionShellCommand(
  sessionId: string,
  payload: LiveSessionShellCommandRequest & { command: string },
): Promise<LiveSession> {
  const result = await apiRequest<
    "POST /api/sessions/{session_id}/shell-command",
    LiveSessionResponsePayload
  >(
    "POST /api/sessions/{session_id}/shell-command",
    pathFor("POST /api/sessions/{session_id}/shell-command", {
      session_id: sessionId,
    }),
    {
      method: "POST",
      body: jsonBody("POST /api/sessions/{session_id}/shell-command", payload),
    },
  );
  return result.session;
}

export async function interruptLiveSession(
  sessionId: string,
): Promise<LiveSession> {
  const result = await apiRequest<
    "POST /api/sessions/{session_id}/interrupt",
    LiveSessionResponsePayload
  >(
    "POST /api/sessions/{session_id}/interrupt",
    pathFor("POST /api/sessions/{session_id}/interrupt", {
      session_id: sessionId,
    }),
    { method: "POST" },
  );
  return result.session;
}

export async function interruptSession(sessionId: string): Promise<LiveSession> {
  const result = await apiRequest<
    "POST /api/sessions/{session_id}/interrupt",
    LiveSessionResponsePayload
  >(
    "POST /api/sessions/{session_id}/interrupt",
    pathFor("POST /api/sessions/{session_id}/interrupt", {
      session_id: sessionId,
    }),
    { method: "POST" },
  );
  return result.session;
}

export async function interruptSessionToolCall(
  sessionId: string,
  callId: string,
  subAgentId: string | null,
): Promise<LiveSession> {
  const result = await apiRequest<
    "POST /api/sessions/{session_id}/tool-calls/{call_id}/interrupt",
    LiveSessionResponsePayload
  >(
    "POST /api/sessions/{session_id}/tool-calls/{call_id}/interrupt",
    pathFor(
      "POST /api/sessions/{session_id}/tool-calls/{call_id}/interrupt",
      {
        session_id: sessionId,
        call_id: callId,
      },
    ),
    {
      method: "POST",
      body: jsonBody(
        "POST /api/sessions/{session_id}/tool-calls/{call_id}/interrupt",
        { sub_agent_id: subAgentId },
      ),
    },
  );
  return result.session;
}

export async function uploadTaskImages(files: File[]): Promise<ImageAttachment[]> {
  const formData = new FormData();
  for (const file of files) {
    formData.append("files", file);
  }
  const result = await apiRequest<
    "POST /api/tasks/images",
    ImageUploadResponsePayload
  >("POST /api/tasks/images", "/api/tasks/images", {
    method: "POST",
    body: formData,
  });
  return result.uploads;
}

export async function uploadSessionImages(
  sessionId: string,
  files: File[],
): Promise<ImageAttachment[]> {
  const formData = new FormData();
  for (const file of files) {
    formData.append("files", file);
  }
  const result = await apiRequest<
    "POST /api/sessions/{session_id}/images",
    ImageUploadResponsePayload
  >(
    "POST /api/sessions/{session_id}/images",
    pathFor("POST /api/sessions/{session_id}/images", {
      session_id: sessionId,
    }),
    {
      method: "POST",
      body: formData,
    },
  );
  return result.uploads;
}

export async function uploadSavedSessionFiles(sessionId: string, files: File[]): Promise<string[]> {
  const body = new FormData();
  for (const file of files) body.append("files", file);
  const endpoint = "POST /api/sessions/{session_id}/files";
  const result = await apiRequest<typeof endpoint, { file_upload_ids: string[] }>(
    endpoint, pathFor(endpoint, { session_id: sessionId }), { method: "POST", body },
  );
  return result.file_upload_ids;
}

export async function uploadSavedSessionImages(
  sessionId: string,
  files: File[],
): Promise<ImageAttachment[]> {
  const formData = new FormData();
  for (const file of files) {
    formData.append("files", file);
  }
  const result = await apiRequest<
    "POST /api/sessions/{session_id}/images",
    ImageUploadResponsePayload
  >(
    "POST /api/sessions/{session_id}/images",
    pathFor("POST /api/sessions/{session_id}/images", {
      session_id: sessionId,
    }),
    {
      method: "POST",
      body: formData,
    },
  );
  return result.uploads;
}

export async function expandSessionInput(folder: string | null, text: string): Promise<ExpandedSessionInput> {
  return apiRequest<"POST /api/sessions/expand-input", ExpandedSessionInput>(
    "POST /api/sessions/expand-input",
    `/api/sessions/expand-input${inFolder("POST /api/sessions/expand-input", folder)}`,
    {
      method: "POST",
      body: jsonBody("POST /api/sessions/expand-input", { text }),
    },
  );
}

export async function enhancePrompt(
  payload: PromptEnhancementPayload,
): Promise<PromptEnhancementResponsePayload> {
  return apiRequest<"POST /api/prompt/enhance", PromptEnhancementResponsePayload>(
    "POST /api/prompt/enhance",
    "/api/prompt/enhance",
    {
      method: "POST",
      body: jsonBody("POST /api/prompt/enhance", payload),
    },
  );
}

export async function requestNewSession(
  sessionId: string,
  profileId: string | null = null,
): Promise<LiveSession> {
  const result = await apiRequest<
    "POST /api/sessions/{session_id}/new-session",
    LiveSessionResponsePayload
  >(
    "POST /api/sessions/{session_id}/new-session",
    pathFor("POST /api/sessions/{session_id}/new-session", {
      session_id: sessionId,
    }),
    {
      method: "POST",
      body: jsonBody("POST /api/sessions/{session_id}/new-session", {
        profile_id: profileId,
      }),
    },
  );
  return result.session;
}

export async function setLiveSessionProfile(
  sessionId: string,
  profileId: string | null,
): Promise<LiveSession> {
  const result = await apiRequest<
    "PUT /api/sessions/{session_id}/profile",
    LiveSessionResponsePayload
  >(
    "PUT /api/sessions/{session_id}/profile",
    pathFor("PUT /api/sessions/{session_id}/profile", {
      session_id: sessionId,
    }),
    {
      method: "PUT",
      body: jsonBody("PUT /api/sessions/{session_id}/profile", {
        profile_id: profileId,
      }),
    },
  );
  return result.session;
}

export async function setSessionProfile(
  sessionId: string,
  profileId: string | null,
): Promise<LiveSession> {
  const result = await apiRequest<
    "PUT /api/sessions/{session_id}/profile",
    LiveSessionResponsePayload
  >(
    "PUT /api/sessions/{session_id}/profile",
    pathFor("PUT /api/sessions/{session_id}/profile", {
      session_id: sessionId,
    }),
    {
      method: "PUT",
      body: jsonBody("PUT /api/sessions/{session_id}/profile", {
        profile_id: profileId,
      }),
    },
  );
  return result.session;
}
