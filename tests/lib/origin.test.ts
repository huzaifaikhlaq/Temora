import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { isSameOriginRequest } from "../../src/lib/origin.ts";

describe("isSameOriginRequest", () => {
  it("returns true when origin matches and sec-fetch-site is same-origin or absent", () => {
    assert.equal(
      isSameOriginRequest("https://temora.app/api/auth/login", "https://temora.app", "same-origin"),
      true,
    );
    assert.equal(
      isSameOriginRequest("https://temora.app/api/auth/login", "https://temora.app", null),
      true,
    );
  });

  it("returns false when origin is missing, mismatched, or sec-fetch-site is cross-site", () => {
    assert.equal(isSameOriginRequest("https://temora.app/api/auth/login", null, "same-origin"), false);
    assert.equal(
      isSameOriginRequest("https://temora.app/api/auth/login", "https://evil.example", "same-origin"),
      false,
    );
    assert.equal(
      isSameOriginRequest("https://temora.app/api/auth/login", "https://temora.app", "cross-site"),
      false,
    );
  });
});
