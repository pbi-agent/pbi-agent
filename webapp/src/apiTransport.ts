import type {
  ApiJsonBody,
  ApiJsonRequestBodies,
  ApiOperation,
  ApiOperationPathParams,
  ApiOperationQueryParams,
  ApiPathParams,
  ApiQueryParams,
  ApiResponse,
} from "./api-types.generated";

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers ?? {});
  if (!(init?.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(path, {
    ...init,
    headers, // must come after ...init so Content-Type is not overwritten
  });
  if (!response.ok) {
    const payload = (await response.json().catch(() => ({}))) as {
      detail?: string;
    };
    throw new ApiError(
      payload.detail || `Request failed: ${response.status}`,
      response.status,
    );
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export async function apiRequest<
  Operation extends ApiOperation,
  Result extends ApiResponse<Operation> = ApiResponse<Operation>,
>(operation: Operation, path: string, init?: RequestInit): Promise<Result> {
  void operation;
  return requestJson<Result>(path, init);
}

export function jsonBody<Operation extends keyof ApiJsonRequestBodies>(
  operation: Operation,
  payload: ApiJsonBody<Operation>,
): string {
  void operation;
  return JSON.stringify(payload);
}

export function queryString<Operation extends keyof ApiOperationQueryParams>(
  operation: Operation,
  params: ApiQueryParams<Operation>,
): string {
  void operation;
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries(params)) {
    if (value == null) continue;
    if (Array.isArray(value)) {
      for (const item of value) query.append(name, String(item));
    } else {
      query.set(name, String(value));
    }
  }
  const encoded = query.toString();
  return encoded ? `?${encoded}` : "";
}

/** Names the folder that a request is about: the workspace, or the worktree of a session. */
export function inFolder<Operation extends keyof ApiOperationQueryParams>(
  operation: Operation & ("folder" extends keyof ApiQueryParams<Operation> ? unknown : never),
  folder: string | null,
): string {
  void operation;
  return folder === null ? "" : `?${new URLSearchParams({ folder })}`;
}

export function pathFor<Operation extends keyof ApiOperationPathParams>(
  operation: Operation,
  params: ApiPathParams<Operation>,
): string {
  const separator = operation.indexOf(" ");
  let path = operation.slice(separator + 1);
  for (const [name, value] of Object.entries(params)) {
    path = path.split(`{${name}}`).join(encodeURIComponent(String(value)));
  }
  return path;
}
