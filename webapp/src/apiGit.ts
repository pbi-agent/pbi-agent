import type { ApiJsonBody, ApiResponse } from "./api-types.generated";
import { apiRequest, inFolder, jsonBody, pathFor, queryString } from "./apiTransport";
import type { CommitText, GitActionResult, GitBranches, GitHistory, GitRequestState, GitWorktree, WorkspaceFileChange, WorkspaceFileDiffPayload } from "./types";

export async function fetchGitHistory(folder: string | null): Promise<GitHistory> {
  return apiRequest("GET /api/git/history", `/api/git/history${inFolder("GET /api/git/history", folder)}`);
}

export async function fetchCommitChanges(folder: string | null, commitId: string): Promise<WorkspaceFileChange[]> {
  const operation = "GET /api/git/commits/{commit_id}/changes";
  const { files } = await apiRequest(operation, `${pathFor(operation, { commit_id: commitId })}${inFolder(operation, folder)}`);
  return files;
}

export async function fetchCommitDiff(folder: string | null, commitId: string, path: string): Promise<WorkspaceFileDiffPayload> {
  const operation = "GET /api/git/commits/{commit_id}/diff";
  return apiRequest<typeof operation, ApiResponse<typeof operation> & WorkspaceFileDiffPayload>(
    operation,
    `${pathFor(operation, { commit_id: commitId })}${queryString(operation, { path, folder })}`,
  );
}

/** With a branch, the commit starts it. */
export async function commitFiles(folder: string | null, payload: ApiJsonBody<"POST /api/git/commit">): Promise<GitActionResult> {
  return apiRequest("POST /api/git/commit", `/api/git/commit${inFolder("POST /api/git/commit", folder)}`, {
    method: "POST",
    body: jsonBody("POST /api/git/commit", payload),
  });
}

export async function discardFiles(folder: string | null, paths: string[]): Promise<GitActionResult> {
  return apiRequest("POST /api/git/discard", `/api/git/discard${inFolder("POST /api/git/discard", folder)}`, {
    method: "POST",
    body: jsonBody("POST /api/git/discard", { paths }),
  });
}

/** Undoes the latest commit, also one made elsewhere, and keeps its changes. */
export async function takeBackCommit(folder: string | null): Promise<GitActionResult> {
  return apiRequest("POST /api/git/take-back", `/api/git/take-back${inFolder("POST /api/git/take-back", folder)}`, { method: "POST" });
}

export async function undoGitAction(folder: string | null): Promise<GitActionResult> {
  return apiRequest("POST /api/git/undo", `/api/git/undo${inFolder("POST /api/git/undo", folder)}`, { method: "POST" });
}

export async function startGitRepository(folder: string | null): Promise<GitActionResult> {
  return apiRequest("POST /api/git/init", `/api/git/init${inFolder("POST /api/git/init", folder)}`, { method: "POST" });
}

export async function writeCommitMessage(folder: string | null, payload: ApiJsonBody<"POST /api/git/message">): Promise<CommitText> {
  return apiRequest("POST /api/git/message", `/api/git/message${inFolder("POST /api/git/message", folder)}`, {
    method: "POST",
    body: jsonBody("POST /api/git/message", payload),
  });
}

/** Worktrees of this workspace that a new session can go on in. */
export async function fetchGitWorktrees(): Promise<GitWorktree[]> {
  return (await apiRequest("GET /api/git/worktrees", "/api/git/worktrees")).worktrees;
}

export async function fetchGitBranches(folder: string | null): Promise<GitBranches> {
  return apiRequest("GET /api/git/branches", `/api/git/branches${inFolder("GET /api/git/branches", folder)}`);
}

/** Changed files come along, unless they are left on the branch they belong to. */
export async function switchBranch(folder: string | null, branch: string, leaveFiles = false): Promise<GitActionResult> {
  return apiRequest("POST /api/git/switch", `/api/git/switch${inFolder("POST /api/git/switch", folder)}`, {
    method: "POST",
    body: jsonBody("POST /api/git/switch", { branch, leave_files: leaveFiles }),
  });
}

export async function createBranch(folder: string | null, branch: string, start: "main" | "here", leaveFiles = false): Promise<GitActionResult> {
  return apiRequest("POST /api/git/branches", `/api/git/branches${inFolder("POST /api/git/branches", folder)}`, {
    method: "POST",
    body: jsonBody("POST /api/git/branches", { branch, start, leave_files: leaveFiles }),
  });
}

/** Puts commits that no server has on a new branch, and takes them off this one. */
export async function moveToBranch(folder: string | null, branch: string): Promise<GitActionResult> {
  return apiRequest("POST /api/git/move", `/api/git/move${inFolder("POST /api/git/move", folder)}`, {
    method: "POST",
    body: jsonBody("POST /api/git/move", { branch }),
  });
}

export async function deleteMergedBranches(folder: string | null): Promise<GitActionResult> {
  return apiRequest("POST /api/git/delete-merged", `/api/git/delete-merged${inFolder("POST /api/git/delete-merged", folder)}`, { method: "POST" });
}

export async function pushCommits(folder: string | null): Promise<GitActionResult> {
  return apiRequest("POST /api/git/push", `/api/git/push${inFolder("POST /api/git/push", folder)}`, { method: "POST" });
}

/** Brings in what others pushed to this branch, or to the main branch. */
export async function getCommits(folder: string | null, source: "server" | "main"): Promise<GitActionResult> {
  return apiRequest("POST /api/git/get-commits", `/api/git/get-commits${inFolder("POST /api/git/get-commits", folder)}`, {
    method: "POST",
    body: jsonBody("POST /api/git/get-commits", { source }),
  });
}

/** Adds the commits of a worktree to the branch that is open in the project folder. */
export async function bringIntoProject(folder: string | null, into: string): Promise<GitActionResult> {
  return apiRequest("POST /api/git/bring-in", `/api/git/bring-in${inFolder("POST /api/git/bring-in", folder)}`, {
    method: "POST",
    body: jsonBody("POST /api/git/bring-in", { into }),
  });
}

/** The pull request of the current branch. Its server is asked, so this can take a second. */
export async function fetchGitRequest(folder: string | null): Promise<GitRequestState> {
  return apiRequest("GET /api/git/request", `/api/git/request${inFolder("GET /api/git/request", folder)}`);
}

export async function writeRequestText(folder: string | null, sessionId: string | null): Promise<string> {
  const { text } = await apiRequest("POST /api/git/request/text", `/api/git/request/text${inFolder("POST /api/git/request/text", folder)}`, {
    method: "POST",
    body: jsonBody("POST /api/git/request/text", { session_id: sessionId }),
  });
  return text;
}

/** Pushes what the server does not have yet, then asks for a review. */
export async function openRequest(folder: string | null, payload: ApiJsonBody<"POST /api/git/request">): Promise<GitActionResult> {
  return apiRequest("POST /api/git/request", `/api/git/request${inFolder("POST /api/git/request", folder)}`, {
    method: "POST",
    body: jsonBody("POST /api/git/request", payload),
  });
}

export async function mergeRequest(folder: string | null, payload: ApiJsonBody<"POST /api/git/request/merge">): Promise<GitActionResult> {
  return apiRequest("POST /api/git/request/merge", `/api/git/request/merge${inFolder("POST /api/git/request/merge", folder)}`, {
    method: "POST",
    body: jsonBody("POST /api/git/request/merge", payload),
  });
}

export async function finishDraft(folder: string | null, number: number): Promise<GitActionResult> {
  return apiRequest("POST /api/git/request/ready", `/api/git/request/ready${inFolder("POST /api/git/request/ready", folder)}`, {
    method: "POST",
    body: jsonBody("POST /api/git/request/ready", { number }),
  });
}
