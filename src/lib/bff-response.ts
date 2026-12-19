import { NextResponse } from "next/server";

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
