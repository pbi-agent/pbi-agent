import type {
  ApiResponse,
  CreateScheduleRequest,
  SchedulePreviewResponse,
  SchedulesResponse,
  UpdateScheduleRequest,
} from "./api-types.generated";
import { apiRequest, jsonBody, pathFor, queryString } from "./apiTransport";
import type { Schedule, ScheduleRun } from "./types";

type ScheduleOperation =
  | "POST /api/schedules"
  | "PATCH /api/schedules/{schedule_id}"
  | "POST /api/schedules/{schedule_id}/run"
  | "POST /api/schedules/{schedule_id}/stop";

async function changedSchedule(operation: ScheduleOperation, path: string, init: RequestInit): Promise<Schedule> {
  const result = await apiRequest<ScheduleOperation, ApiResponse<ScheduleOperation>>(operation, path, init);
  return result.schedule;
}

export async function fetchSchedules(): Promise<SchedulesResponse> {
  return apiRequest("GET /api/schedules", "/api/schedules");
}

export async function createSchedule(payload: CreateScheduleRequest): Promise<Schedule> {
  return changedSchedule("POST /api/schedules", "/api/schedules", {
    method: "POST",
    body: jsonBody("POST /api/schedules", payload),
  });
}

export async function updateSchedule(scheduleId: string, payload: UpdateScheduleRequest): Promise<Schedule> {
  const operation = "PATCH /api/schedules/{schedule_id}";
  return changedSchedule(operation, pathFor(operation, { schedule_id: scheduleId }), {
    method: "PATCH",
    body: jsonBody(operation, payload),
  });
}

export async function deleteSchedule(scheduleId: string): Promise<void> {
  const operation = "DELETE /api/schedules/{schedule_id}";
  await apiRequest(operation, pathFor(operation, { schedule_id: scheduleId }), { method: "DELETE" });
}

export async function runSchedule(scheduleId: string): Promise<Schedule> {
  const operation = "POST /api/schedules/{schedule_id}/run";
  return changedSchedule(operation, pathFor(operation, { schedule_id: scheduleId }), { method: "POST" });
}

export async function stopSchedule(scheduleId: string): Promise<Schedule> {
  const operation = "POST /api/schedules/{schedule_id}/stop";
  return changedSchedule(operation, pathFor(operation, { schedule_id: scheduleId }), { method: "POST" });
}

export async function fetchScheduleRuns(
  scheduleId: string,
  options: { status?: ScheduleRun["status"]; limit?: number; offset?: number } = {},
): Promise<ScheduleRun[]> {
  const operation = "GET /api/schedules/{schedule_id}/runs";
  const path = pathFor(operation, { schedule_id: scheduleId }) + queryString(operation, options);
  return (await apiRequest(operation, path)).runs;
}

export async function previewSchedule(cron: string): Promise<SchedulePreviewResponse> {
  return apiRequest("POST /api/schedules/preview", "/api/schedules/preview", {
    method: "POST",
    body: jsonBody("POST /api/schedules/preview", { cron }),
  });
}
