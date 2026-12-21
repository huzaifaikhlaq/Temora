import "server-only";

import { cookies } from "next/headers";

import { SESSION_COOKIE } from "@/lib/identity";
import { buildServiceApiUrl, getRequiredEnvUrl } from "@/lib/service-url";

/**
 * Configuration for forwarding an authenticated BFF request to a downstream service.
 */
export interface BffFetchConfig {
  /** Environment variable holding the service base URL (e.g. `PROJECT_API_URL`). */
  envKey: string;
  /** Optional request timeout in milliseconds applied when no `signal` is provided. */
  timeoutMs?: number;
}

/**
 * Forward an authenticated BFF request to a downstream Django service.
 */
export async function bffServiceFetch(
  config: BffFetchConfig,
  path: string,
  options: RequestInit = {},
): Promise<Response> {
  const baseUrl = getRequiredEnvUrl(config.envKey);
  const session = (await cookies()).get(SESSION_COOKIE)?.value;

  if (!session) {
    return Response.json({ detail: "Not authenticated" }, { status: 401 });
  }

  const headers = new Headers(options.headers);
  headers.set("Accept", "application/json");
  headers.set("Content-Type", "application/json");
  headers.set("Authorization", `Bearer ${session}`);

  const signal =
    options.signal ?? (config.timeoutMs !== undefined ? AbortSignal.timeout(config.timeoutMs) : undefined);

  return fetch(buildServiceApiUrl(baseUrl, path), {
    ...options,
    headers,
    cache: "no-store",
    redirect: "manual",
    ...(signal ? { signal } : {}),
  });
}
