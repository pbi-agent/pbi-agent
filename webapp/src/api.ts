import type { ApiQueryParams } from "./api-types.generated";
import type {
  AllRunsPayload,
  BoardStage,
  BootstrapPayload,
  DashboardStatsPayload,
  RunFilterValuesPayload,
  ObservabilityEvent,
  RunDetail,
  RunSession,
  SessionContextPart,
  TaskRecord,
  WorkspaceListPayload,
  WorkspacePickerPayload,
  WorkspaceSwitchPayload,
} from "./types";
import { apiRequest, jsonBody, pathFor, queryString, requestJson } from "./apiTransport";

export { ApiError } from "./apiTransport";
export * from "./apiConfig";
export * from "./apiGit";
export * from "./apiSchedules";
export * from "./apiSessions";

type BoardStagesResponsePayload = { board_stages: BoardStage[] };
type TaskListResponsePayload = { tasks: TaskRecord[] };
type TaskResponsePayload = { task: TaskRecord };
type SessionRunsResponsePayload = { runs: RunSession[] };
type RunDetailResponsePayload = RunDetail;
type DashboardStatsQuery = ApiQueryParams<"GET /api/dashboard/stats"> & {
  scope?: "workspace" | "global";
};
type RunFilterValuesQuery = ApiQueryParams<"GET /api/dashboard/run-filter-values"> & {
  scope?: "workspace" | "global";
};
type AllRunsQuery = ApiQueryParams<"GET /api/runs"> & {
  scope?: "workspace" | "global";
};

export function eventStreamUrl(path: string): string {
  return `${window.location.origin}${path}`;
}

export async function fetchBootstrap(): Promise<BootstrapPayload> {
  return apiRequest<"GET /api/bootstrap", BootstrapPayload>(
    "GET /api/bootstrap",
    "/api/bootstrap",
  );
}

export async function fetchRecentWorkspaces(): Promise<WorkspaceListPayload> {
  return requestJson<WorkspaceListPayload>("/api/workspaces/recent");
}

export async function switchWorkspace(
  directoryKey: string,
): Promise<WorkspaceSwitchPayload> {
  return requestJson<WorkspaceSwitchPayload>("/api/workspaces/switch", {
    method: "POST",
    body: JSON.stringify({ directory_key: directoryKey }),
  });
}

export async function pickWorkspace(): Promise<WorkspacePickerPayload> {
  return requestJson<WorkspacePickerPayload>("/api/workspaces/pick", {
    method: "POST",
    body: JSON.stringify({}),
  });
}

export async function fetchTasks(): Promise<TaskRecord[]> {
  const result = await apiRequest<"GET /api/tasks", TaskListResponsePayload>(
    "GET /api/tasks",
    "/api/tasks",
  );
  return result.tasks;
}

export async function fetchBoardStages(): Promise<BoardStage[]> {
  const result = await apiRequest<
    "GET /api/board/stages",
    BoardStagesResponsePayload
  >("GET /api/board/stages", "/api/board/stages");
  return result.board_stages;
}

export async function updateBoardStages(
  payload: {
    board_stages: Array<{
      id?: string | null;
      name: string;
      profile_id?: string | null;
      command_id?: string | null;
      auto_start?: boolean;
    }>;
  },
): Promise<BoardStage[]> {
  const result = await apiRequest<
    "PUT /api/board/stages",
    BoardStagesResponsePayload
  >("PUT /api/board/stages", "/api/board/stages", {
    method: "PUT",
    body: jsonBody("PUT /api/board/stages", payload),
  });
  return result.board_stages;
}

type TaskWritePayload = Partial<TaskRecord> & {
  title?: string;
  prompt?: string;
  profile_id?: string | null;
  image_upload_ids?: string[];
};

export async function createTask(
  payload: TaskWritePayload & {
    title: string;
    prompt: string;
  },
): Promise<TaskRecord> {
  const result = await apiRequest<"POST /api/tasks", TaskResponsePayload>(
    "POST /api/tasks",
    "/api/tasks",
    {
      method: "POST",
      body: jsonBody("POST /api/tasks", payload),
    },
  );
  return result.task;
}

export async function updateTask(
  taskId: string,
  payload: TaskWritePayload,
): Promise<TaskRecord> {
  const result = await apiRequest<
    "PATCH /api/tasks/{task_id}",
    TaskResponsePayload
  >(
    "PATCH /api/tasks/{task_id}",
    pathFor("PATCH /api/tasks/{task_id}", { task_id: taskId }),
    {
      method: "PATCH",
      body: jsonBody("PATCH /api/tasks/{task_id}", payload),
    },
  );
  return result.task;
}

export async function deleteTask(taskId: string): Promise<void> {
  await apiRequest<"DELETE /api/tasks/{task_id}">(
    "DELETE /api/tasks/{task_id}",
    pathFor("DELETE /api/tasks/{task_id}", { task_id: taskId }),
    { method: "DELETE" },
  );
}

export async function runTask(taskId: string): Promise<TaskRecord> {
  const result = await apiRequest<
    "POST /api/tasks/{task_id}/run",
    TaskResponsePayload
  >(
    "POST /api/tasks/{task_id}/run",
    pathFor("POST /api/tasks/{task_id}/run", { task_id: taskId }),
    { method: "POST" },
  );
  return result.task;
}

/** Estimated tokens of what every request of the session carries besides its messages. */
export async function fetchSessionContext(sessionId: string): Promise<SessionContextPart[]> {
  const result = await apiRequest<
    "GET /api/sessions/{session_id}/context",
    { parts: SessionContextPart[] }
  >(
    "GET /api/sessions/{session_id}/context",
    pathFor("GET /api/sessions/{session_id}/context", { session_id: sessionId }),
  );
  return result.parts;
}

export async function fetchSessionRuns(sessionId: string): Promise<RunSession[]> {
  const result = await apiRequest<
    "GET /api/sessions/{session_id}/runs",
    SessionRunsResponsePayload
  >(
    "GET /api/sessions/{session_id}/runs",
    pathFor("GET /api/sessions/{session_id}/runs", {
      session_id: sessionId,
    }),
  );
  return result.runs;
}

export async function fetchRunDetail(
  runSessionId: string,
  scope?: "workspace" | "global",
): Promise<RunDetail> {
  const qs = queryString("GET /api/runs/{run_session_id}", { scope });
  return apiRequest<
    "GET /api/runs/{run_session_id}",
    RunDetailResponsePayload
  >(
    "GET /api/runs/{run_session_id}",
    `${pathFor("GET /api/runs/{run_session_id}", {
      run_session_id: runSessionId,
    })}${qs}`,
  );
}

export async function fetchRunEvent(
  runSessionId: string,
  stepIndex: number,
  scope?: "workspace" | "global",
): Promise<ObservabilityEvent> {
  const qs = queryString("GET /api/runs/{run_session_id}/events/{step_index}", { scope });
  return apiRequest<
    "GET /api/runs/{run_session_id}/events/{step_index}",
    ObservabilityEvent
  >(
    "GET /api/runs/{run_session_id}/events/{step_index}",
    `${pathFor("GET /api/runs/{run_session_id}/events/{step_index}", {
      run_session_id: runSessionId,
      step_index: stepIndex,
    })}${qs}`,
  );
}

export async function fetchDashboardStats(
  params: DashboardStatsQuery,
): Promise<DashboardStatsPayload> {
  const qs = queryString("GET /api/dashboard/stats", params);
  return apiRequest<"GET /api/dashboard/stats", DashboardStatsPayload>(
    "GET /api/dashboard/stats",
    `/api/dashboard/stats${qs}`,
  );
}

export async function fetchAllRuns(params: AllRunsQuery): Promise<AllRunsPayload> {
  const qs = queryString("GET /api/runs", params);
  return apiRequest<"GET /api/runs", AllRunsPayload>(
    "GET /api/runs",
    `/api/runs${qs}`,
  );
}

export async function fetchRunFilterValues(
  params: RunFilterValuesQuery,
): Promise<RunFilterValuesPayload> {
  const qs = queryString("GET /api/dashboard/run-filter-values", params);
  return apiRequest<
    "GET /api/dashboard/run-filter-values",
    RunFilterValuesPayload
  >(
    "GET /api/dashboard/run-filter-values",
    `/api/dashboard/run-filter-values${qs}`,
  );
}

export function workspaceImageUrl(folder: string | null, path: string): string {
  return `/api/files/image${queryString("GET /api/files/image", { path, folder })}`;
}

export function browserRecordingUrl(id: string): string {
  return `/api/browser/recordings/${encodeURIComponent(id)}`;
}

export function browserRecordingVideoUrl(id: string): string {
  return `${browserRecordingUrl(id)}/video`;
}

export function workspaceMediaUrl(folder: string | null, path: string): string {
  return `/api/files/media${queryString("GET /api/files/media", { path, folder })}`;
}
