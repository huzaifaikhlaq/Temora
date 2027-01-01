import assert from "node:assert/strict";
import { afterEach, describe, it } from "node:test";

import { buildServiceApiUrl, getRequiredEnvUrl } from "./service-url.ts";

describe("getRequiredEnvUrl", () => {
  const envKey = "TEMORA_TEST_SERVICE_URL";

  afterEach(() => {
    delete process.env[envKey];
  });

  it("throws when the environment variable is missing or blank", () => {
    assert.throws(() => getRequiredEnvUrl(envKey), /TEMORA_TEST_SERVICE_URL is required/);

    process.env[envKey] = "   ";
    assert.throws(() => getRequiredEnvUrl(envKey), /TEMORA_TEST_SERVICE_URL is required/);
  });

  it("trims whitespace and strips trailing slashes", () => {
    process.env[envKey] = "  http://localhost:8001///  ";
    assert.equal(getRequiredEnvUrl(envKey), "http://localhost:8001");
  });
});

describe("buildServiceApiUrl", () => {
  it("normalizes base and path slashes", () => {
    assert.equal(
      buildServiceApiUrl("http://localhost:8001/", "/workspaces/123/"),
      "http://localhost:8001/api/workspaces/123/",
    );
  });

  it("handles empty path cleanly", () => {
    assert.equal(buildServiceApiUrl("http://localhost:8001", "/"), "http://localhost:8001/api/");
  });

  it("strips multiple leading and trailing slashes from base and path", () => {
    assert.equal(
      buildServiceApiUrl("http://localhost:8001///", "///sprints/123/report///"),
      "http://localhost:8001/api/sprints/123/report/",
    );
    assert.equal(buildServiceApiUrl("http://localhost:8001", ""), "http://localhost:8001/api/");
  });
});
