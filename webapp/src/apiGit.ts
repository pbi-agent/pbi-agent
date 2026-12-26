import type { ApiJsonBody, ApiResponse } from "./api-types.generated";
import { apiRequest, jsonBody, pathFor, queryString } from "./apiTransport";
import type { GitActionResult, GitBranches, GitHistory, WorkspaceFileChange, WorkspaceFileDiffPayload } from "./types";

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

export async function fetchGitBranches(): Promise<GitBranches> {
  return apiRequest("GET /api/git/branches", "/api/git/branches");
}

/** Changed files come along, unless they are left on the branch they belong to. */
export async function switchBranch(branch: string, leaveFiles = false): Promise<GitActionResult> {
  return apiRequest("POST /api/git/switch", "/api/git/switch", {
    method: "POST",
    body: jsonBody("POST /api/git/switch", { branch, leave_files: leaveFiles }),
  });
}

export async function createBranch(branch: string, start: "main" | "here", leaveFiles = false): Promise<GitActionResult> {
  return apiRequest("POST /api/git/branches", "/api/git/branches", {
    method: "POST",
    body: jsonBody("POST /api/git/branches", { branch, start, leave_files: leaveFiles }),
  });
}

/** Puts commits that no server has on a new branch, and takes them off this one. */
export async function moveToBranch(branch: string): Promise<GitActionResult> {
  return apiRequest("POST /api/git/move", "/api/git/move", {
    method: "POST",
    body: jsonBody("POST /api/git/move", { branch }),
  });
}

export async function deleteMergedBranches(): Promise<GitActionResult> {
  return apiRequest("POST /api/git/delete-merged", "/api/git/delete-merged", { method: "POST" });
}

export async function pushCommits(): Promise<GitActionResult> {
  return apiRequest("POST /api/git/push", "/api/git/push", { method: "POST" });
}

/** Brings in what others pushed to this branch, or to the main branch. */
export async function getCommits(source: "server" | "main"): Promise<GitActionResult> {
  return apiRequest("POST /api/git/get-commits", "/api/git/get-commits", {
    method: "POST",
    body: jsonBody("POST /api/git/get-commits", { source }),
  });
}
