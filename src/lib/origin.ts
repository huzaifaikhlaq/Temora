/**
 * Check whether an incoming request's `Origin` and `Sec-Fetch-Site` headers match the target URL origin.
 */
export function isSameOriginRequest(
  requestUrl: string,
  originHeader: string | null,
  secFetchSite: string | null,
): boolean {
  if (!originHeader) {
    return false;
  }

  return originHeader === new URL(requestUrl).origin && (!secFetchSite || secFetchSite === "same-origin");
}
