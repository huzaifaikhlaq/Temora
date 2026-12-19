const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const SAFE_PATH_SEGMENT_RE = /^[a-zA-Z0-9_-]{1,100}$/;

/**
 * Return true when the given value is a valid UUID string.
 */
export function isUuid(value: string | undefined | null): value is string {
  return typeof value === "string" && UUID_RE.test(value);
}

/**
 * Return true when a BFF path segment contains only safe URL characters (1–100 chars).
 */
export function isSafePathSegment(segment: string): boolean {
  return SAFE_PATH_SEGMENT_RE.test(segment);
}
