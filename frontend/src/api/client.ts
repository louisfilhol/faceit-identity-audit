// SPDX-License-Identifier: AGPL-3.0-only
/** Central API client.
 *
 * Every network call goes through this file so JSON parsing, error
 * extraction, cancellation, and HTTP 202 handling live in exactly one place.
 * Components never call `fetch` directly. When demo mode is active, requests
 * are answered from invented data instead of the network.
 */

import { isDemoMode } from "@/demo/demoMode";
import { demoResponse } from "@/demo/demoServer";

/** Error raised for non-2xx responses, network failures, and invalid JSON. */
export class ApiError extends Error {
  /** HTTP status code when the server answered; undefined for network errors. */
  readonly status: number | undefined;

  constructor(message: string, status?: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

/** True when asking again can change the answer: the server was away or failed,
 * as opposed to refusing. */
export function canRetry(error: unknown): boolean {
  return !(error instanceof ApiError) || (error.status ?? 500) >= 500;
}

/** True when the server answered that the thing does not exist. */
export function isNotFound(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404;
}

/** A sentence to show. The server writes one for every expected error. */
function extractMessage(payload: unknown, status: number): string {
  if (payload && typeof payload === "object") {
    const detail = (payload as Record<string, unknown>).detail;
    if (typeof detail === "string" && detail) return detail;
    // FastAPI describes a malformed request with a list meant for developers.
    if (Array.isArray(detail)) {
      return "The app did not understand this request. Check what you typed.";
    }
  }
  return `Something went wrong in the app (error ${status}). The terminal it runs in may say why.`;
}

interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  /** JSON-serializable body; sent with an application/json content type. */
  json?: unknown;
  /** Raw init passthrough for multipart uploads. */
  body?: BodyInit;
  signal?: AbortSignal;
}

/**
 * Perform one JSON API request. Both 200 and 202 are success statuses
 * (background ingest jobs are accepted asynchronously).
 */
export async function requestJson<T>(
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const { method = "GET", json, body, signal } = options;

  let response: Response;
  if (isDemoMode()) {
    // Demo mode is hermetic: requests are answered from invented data or not
    // at all — an unknown endpoint must never leak out to a real server.
    const demo = await demoResponse(path, method, json);
    if (!demo) {
      throw new ApiError(
        `Demo mode has no answer for ${method} ${path}. This is a bug.`,
        501,
      );
    }
    response = demo;
  } else {
    try {
      response = await fetch(path, {
        method,
        signal,
        ...(body !== undefined ? { body } : {}),
        ...(json !== undefined
          ? {
              body: JSON.stringify(json),
              headers: { "Content-Type": "application/json" },
            }
          : {}),
      });
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") throw err;
      throw new ApiError("The app is not answering. Is it still running?");
    }
  }

  let payload: unknown = null;
  const text = await response.text();
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = null;
    }
  }

  if (!response.ok) {
    throw new ApiError(
      extractMessage(payload, response.status),
      response.status,
    );
  }
  return payload as T;
}

/** Download a file. In demo mode, `url` is a file of the site itself. */
export async function requestBytes(
  url: string,
  signal?: AbortSignal,
): Promise<ArrayBuffer> {
  const response = await fetch(url, { signal });
  if (!response.ok) throw new ApiError(response.statusText, response.status);
  return response.arrayBuffer();
}

/** Build a query string, skipping empty parameters. */
export function withQuery(
  path: string,
  params: Record<string, string | number | boolean | undefined | null>,
): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, String(value));
    }
  }
  const qs = search.toString();
  return qs ? `${path}?${qs}` : path;
}
