import { readCsrfCookie } from "../auth/cookies";
import { ApiError } from "./errors";

/** Shared bounded session requests. Cancelled views never update stale UI. */
export async function jsonRequest<T>(url: string, options: {
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  payload?: unknown;
  signal?: AbortSignal;
} = {}): Promise<T> {
  const method = options.method ?? "GET";
  const headers: Record<string, string> = {};
  if (method !== "GET") {
    const csrf = readCsrfCookie();
    if (!csrf) throw new ApiError(403, "Your security cookie is missing. Reload and try again.");
    headers["X-CSRF-Token"] = csrf;
  }
  if (options.payload !== undefined) headers["Content-Type"] = "application/json";
  let response: Response;
  try {
    response = await fetch(url, {
      method, headers, credentials: "same-origin", cache: "no-store",
      body: options.payload === undefined ? undefined : JSON.stringify(options.payload),
      signal: options.signal ? AbortSignal.any([options.signal, AbortSignal.timeout(15000)]) : AbortSignal.timeout(15000),
    });
  } catch (reason) {
    if (options.signal?.aborted) throw reason;
    throw new ApiError(0, "Unable to reach StudentSuccessful. Please try again.");
  }
  if (!response.ok) {
    const message = response.status === 401 ? "Your session has ended. Please log in again."
      : response.status === 409 ? "This changed elsewhere. Refresh and try again."
        : response.status === 429 ? "The transfer budget is reached. Optional work is paused."
          : "This request could not be completed. Please try again.";
    throw new ApiError(response.status, message);
  }
  if (response.status === 204) return undefined as T;
  try { return await response.json() as T; }
  catch { throw new ApiError(response.status, "Unexpected response. Reload and try again."); }
}
