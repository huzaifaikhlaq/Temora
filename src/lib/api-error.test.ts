import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { extractErrorDetail } from "./api-error.ts";

describe("extractErrorDetail", () => {
  it("returns trimmed string payloads directly", () => {
    assert.equal(extractErrorDetail("  Unauthorized  ", "Fallback"), "Unauthorized");
  });

  it("extracts detail, message, or error fields in priority order", () => {
    assert.equal(
      extractErrorDetail({ detail: "  Bad token ", message: "Ignored" }, "Fallback"),
      "Bad token",
    );
    assert.equal(extractErrorDetail({ message: "Not found" }, "Fallback"), "Not found");
    assert.equal(extractErrorDetail({ error: "Upstream error" }, "Fallback"), "Upstream error");
  });

  it("returns fallback when payload is null, empty, or lacks string fields", () => {
    assert.equal(extractErrorDetail(null, "Fallback"), "Fallback");
    assert.equal(extractErrorDetail({}, "Fallback"), "Fallback");
    assert.equal(extractErrorDetail({ detail: "   ", code: 500 }, "Fallback"), "Fallback");
  });

  it("skips blank higher-priority fields and handles primitive payloads", () => {
    assert.equal(
      extractErrorDetail({ detail: "   ", message: "  Rate limited  ", error: "Ignored" }, "Fallback"),
      "Rate limited",
    );
    assert.equal(extractErrorDetail(404, "Fallback"), "Fallback");
    assert.equal(extractErrorDetail("   ", "Fallback"), "Fallback");
  });
});
