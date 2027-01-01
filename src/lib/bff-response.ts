import { NextResponse } from "next/server";

import { ACTIVE_WORKSPACE_COOKIE } from "@/lib/cookies";
import { SESSION_COOKIE } from "@/lib/identity";

/**
 * Return a non-cacheable JSON error response from a BFF route handler.
 */
export function bffErrorResponse(detail: string, status: number): NextResponse {
  return NextResponse.json(
    { detail },
    {
      status,
      headers: { "Cache-Control": "no-store" },
    },
  );
}

/**
 * Clear authentication and active workspace cookies on a BFF response (e.g. after upstream 401).
 */
export function clearSessionCookies(response: NextResponse): NextResponse {
  response.cookies.delete(SESSION_COOKIE);
  response.cookies.delete(ACTIVE_WORKSPACE_COOKIE);
  return response;
}
