/** Thin client for the p06 API. The key is held in memory only; nothing is written to storage. */

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly requestId: string | null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export function parseErrorBody(status: number, body: unknown): ApiError {
  const error = (body as { error?: { code?: unknown; message?: unknown }; request_id?: unknown } | null)?.error;
  const code = typeof error?.code === "string" ? error.code : "HTTP_ERROR";
  const message = typeof error?.message === "string" ? error.message : `Request failed with HTTP ${status}`;
  const requestId = typeof (body as { request_id?: unknown } | null)?.request_id === "string"
    ? (body as { request_id: string }).request_id
    : null;
  return new ApiError(status, code, message, requestId);
}

export async function apiRequest<T>(
  apiKey: string,
  path: string,
  init: { method?: string; body?: unknown; idempotencyKey?: string } = {},
): Promise<T> {
  const headers: Record<string, string> = { "X-API-Key": apiKey, Accept: "application/json" };
  if (init.body !== undefined) headers["Content-Type"] = "application/json";
  if (init.idempotencyKey) headers["Idempotency-Key"] = init.idempotencyKey;
  const response = await fetch(path, {
    method: init.method ?? "GET",
    headers,
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
  });
  const text = await response.text();
  const parsed: unknown = text ? JSON.parse(text) : null;
  if (!response.ok) throw parseErrorBody(response.status, parsed);
  return parsed as T;
}

export function newIdempotencyKey(): string {
  return `ui-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}
