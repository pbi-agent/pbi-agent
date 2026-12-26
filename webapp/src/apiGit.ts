import type { ApiJsonBody, ApiResponse } from "./api-types.generated";
import { apiRequest, jsonBody, pathFor, queryString } from "./apiTransport";
import type { GitActionResult, GitHistory, WorkspaceFileChange, WorkspaceFileDiffPayload } from "./types";

export async function fetchGitHistory(): Promise<GitHistory> {
  return apiRequest("GET /api/git/history", "/api/git/history");
}

export async function fetchCommitChanges(commitId: string): Promise<WorkspaceFileChange[]> {
  const operation = "GET /api/git/commits/{commit_id}/changes";
  const { files } = await apiRequest(operation, pathFor(operation, { commit_id: commitId }));
  return files;
}

export async function fetchCommitDiff(commitId: string, path: string): Promise<WorkspaceFileDiffPayload> {
  const operation = "GET /api/git/commits/{commit_id}/diff";
  return apiRequest<typeof operation, ApiResponse<typeof operation> & WorkspaceFileDiffPayload>(
    operation,
    `${pathFor(operation, { commit_id: commitId })}${queryString(operation, { path })}`,
  );
}

export async function commitFiles(paths: string[], message: string): Promise<GitActionResult> {
  return apiRequest("POST /api/git/commit", "/api/git/commit", {
    method: "POST",
    body: jsonBody("POST /api/git/commit", { paths, message }),
  });
}

export async function discardFiles(paths: string[]): Promise<GitActionResult> {
  return apiRequest("POST /api/git/discard", "/api/git/discard", {
    method: "POST",
    body: jsonBody("POST /api/git/discard", { paths }),
  });
}

/** Undoes the latest commit, also one made elsewhere, and keeps its changes. */
export async function takeBackCommit(): Promise<GitActionResult> {
  return apiRequest("POST /api/git/take-back", "/api/git/take-back", { method: "POST" });
}

export async function undoGitAction(): Promise<GitActionResult> {
  return apiRequest("POST /api/git/undo", "/api/git/undo", { method: "POST" });
}

export async function startGitRepository(): Promise<GitActionResult> {
  return apiRequest("POST /api/git/init", "/api/git/init", { method: "POST" });
}

export async function writeCommitMessage(payload: ApiJsonBody<"POST /api/git/message">): Promise<string> {
  const { text } = await apiRequest("POST /api/git/message", "/api/git/message", {
    method: "POST",
    body: jsonBody("POST /api/git/message", payload),
  });
  return text;
}
