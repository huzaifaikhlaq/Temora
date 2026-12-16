import "server-only";

import { bffServiceFetch } from "@/lib/bff-fetch";

const PROJECT_FETCH_CONFIG = {
  envKey: "PROJECT_API_URL",
} as const;

/**
 * Forward an authenticated request to the Project service API.
 */
export async function projectFetch(path: string, options: RequestInit = {}): Promise<Response> {
  return bffServiceFetch(PROJECT_FETCH_CONFIG, path, options);
}
