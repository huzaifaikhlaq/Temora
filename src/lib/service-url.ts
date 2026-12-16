/**
 * Read a required service base URL from `process.env`, stripping any trailing slash.
 */
export function getRequiredEnvUrl(envKey: string): string {
  const value = process.env[envKey]?.trim();

  if (!value) {
    throw new Error(`${envKey} is required`);
  }

  return value.replace(/\/+$/, "");
}

/**
 * Build a normalized Django service API URL with a trailing slash.
 */
export function buildServiceApiUrl(baseUrl: string, path: string): string {
  const normalizedBase = baseUrl.replace(/\/+$/, "");
  const normalizedPath = path.replace(/^\/+|\/+$/g, "");

  if (!normalizedPath) {
    return `${normalizedBase}/api/`;
  }

  return `${normalizedBase}/api/${normalizedPath}/`;
}
