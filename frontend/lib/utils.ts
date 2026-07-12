import { clsx, type ClassValue } from "clsx"
import { twMerge } from "tailwind-merge"

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

// ---------------------------------------------------------------------------
// Shared API fetch wrapper
// ---------------------------------------------------------------------------

const HEADERS: HeadersInit = {
  "ngrok-skip-browser-warning": "true",
};

export type HttpMethod = "GET" | "POST" | "PATCH" | "PUT" | "DELETE";

export interface ApiFetchOptions {
  method?: HttpMethod;
  body?: unknown;
  headers?: HeadersInit;
  token?: string;
}

/**
 * Lightweight wrapper around `fetch` that:
 * - Always includes the ngrok bypass header
 * - Serialises JSON bodies automatically
 * - Attaches an optional Bearer token
 * - Returns parsed JSON (or null for 204 No Content)
 * - Throws on non-2xx responses with the server error detail
 */
export async function apiFetch<T = unknown>(
  url: string,
  options: ApiFetchOptions = {}
): Promise<T> {
  const { method = "GET", body, headers: extraHeaders, token } = options;

  const mergedHeaders: HeadersInit = {
    ...HEADERS,
    "Content-Type": "application/json",
    ...extraHeaders,
  };

  let activeToken = token;
  if (!activeToken && typeof window !== "undefined") {
    activeToken = localStorage.getItem("ant_wms_token") || undefined;
  }

  if (activeToken) {
    (mergedHeaders as Record<string, string>)["Authorization"] = `Bearer ${activeToken}`;
  }

  const res = await fetch(url, {
    method,
    headers: mergedHeaders,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });

  if (!res.ok) {
    const errorBody = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(errorBody.detail || `Request failed with status ${res.status}`);
  }

  // 204 No Content — nothing to parse
  if (res.status === 204) {
    return null as T;
  }

  return res.json() as Promise<T>;
}
