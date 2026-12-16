import "server-only";

import { bffServiceFetch } from "@/lib/bff-fetch";

const ISSUE_FETCH_CONFIG = {
  envKey: "ISSUE_API_URL",
} as const;

/**
 * Forward an authenticated request to the Issue service API.
 */
export async function issueFetch(path: string, options: RequestInit = {}): Promise<Response> {
  return bffServiceFetch(ISSUE_FETCH_CONFIG, path, options);
}
