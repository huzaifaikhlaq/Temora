import "server-only";

import { bffServiceFetch } from "@/lib/bff-fetch";

const BILLING_FETCH_CONFIG = {
  envKey: "BILLING_API_URL",
  timeoutMs: 60000,
} as const;

/**
 * Forward an authenticated request to the Billing service API.
 */
export async function billingFetch(path: string, options: RequestInit = {}): Promise<Response> {
  return bffServiceFetch(BILLING_FETCH_CONFIG, path, options);
}
