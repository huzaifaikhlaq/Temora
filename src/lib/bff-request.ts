/**
 * Result of validating and reading a JSON request body in a BFF route handler.
 */
export type JsonBodyResult =
  | { ok: true; body: string }
  | { ok: false; status: 400 | 413 | 415; detail: string };

/**
 * Default maximum allowed JSON request body length (64 KiB).
 */
export const DEFAULT_MAX_JSON_BODY_BYTES = 65_536;

/**
 * Validate that a request carries a JSON content type, stays within `maxBytes`,
 * and parses cleanly as JSON.
 */
export async function readJsonRequestBody(
  request: Request,
  maxBytes: number = DEFAULT_MAX_JSON_BODY_BYTES,
): Promise<JsonBodyResult> {
  const contentType = request.headers.get("content-type")?.split(";")[0]?.trim().toLowerCase();

  if (contentType !== "application/json") {
    return { ok: false, status: 415, detail: "Expected JSON" };
  }

  let body: string;

  try {
    body = await request.text();
  } catch {
    return { ok: false, status: 400, detail: "Invalid JSON" };
  }

  if (body.length > maxBytes) {
    return { ok: false, status: 413, detail: "Request too large" };
  }

  try {
    JSON.parse(body);
  } catch {
    return { ok: false, status: 400, detail: "Invalid JSON" };
  }

  return { ok: true, body };
}
