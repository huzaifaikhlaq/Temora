import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { DEFAULT_MAX_JSON_BODY_BYTES, readJsonRequestBody } from "./bff-request.ts";

function makeRequest(body: string, contentType?: string): Request {
  const headers = new Headers();
  if (contentType !== undefined) {
    headers.set("content-type", contentType);
  }
  return new Request("https://temora.app/api/test", {
    method: "POST",
    headers,
    body,
  });
}

describe("readJsonRequestBody", () => {
  it("returns ok and raw body for valid JSON with charset parameter", async () => {
    const payload = JSON.stringify({ name: "Temora" });
    const result = await readJsonRequestBody(
      makeRequest(payload, "application/json; charset=utf-8"),
    );

    assert.deepEqual(result, { ok: true, body: payload });
  });

  it("rejects non-JSON or missing content-type with 415", async () => {
    const missing = await readJsonRequestBody(makeRequest("{}"));
    assert.deepEqual(missing, { ok: false, status: 415, detail: "Expected JSON" });

    const plain = await readJsonRequestBody(makeRequest("{}", "text/plain"));
    assert.deepEqual(plain, { ok: false, status: 415, detail: "Expected JSON" });
  });

  it("rejects oversized payloads with 413", async () => {
    const oversized = JSON.stringify({ data: "x".repeat(DEFAULT_MAX_JSON_BODY_BYTES) });
    const result = await readJsonRequestBody(makeRequest(oversized, "application/json"));

    assert.deepEqual(result, { ok: false, status: 413, detail: "Request too large" });
  });

  it("respects custom maxBytes limit", async () => {
    const payload = JSON.stringify({ data: "1234567890" });
    const result = await readJsonRequestBody(makeRequest(payload, "application/json"), 8);

    assert.deepEqual(result, { ok: false, status: 413, detail: "Request too large" });
  });

  it("rejects malformed JSON with 400", async () => {
    const result = await readJsonRequestBody(makeRequest("{invalid", "application/json"));

    assert.deepEqual(result, { ok: false, status: 400, detail: "Invalid JSON" });
  });
});
