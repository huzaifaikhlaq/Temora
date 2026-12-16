import "server-only";

import { bffServiceFetch } from "@/lib/bff-fetch";

const WORKSPACE_FETCH_CONFIG = {
  envKey: "WORKSPACE_API_URL",
} as const;

/**
 * Forward an authenticated request to the Workspace service API.
 */
export async function workspaceFetch(path: string, options: RequestInit = {}): Promise<Response> {
  return bffServiceFetch(WORKSPACE_FETCH_CONFIG, path, options);
}
