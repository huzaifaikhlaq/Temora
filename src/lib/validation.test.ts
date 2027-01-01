import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { isSafePathSegment, isUuid } from "./validation.ts";

describe("isUuid", () => {
  it("accepts valid UUIDs regardless of case", () => {
    assert.equal(isUuid("123e4567-e89b-12d3-a456-426614174000"), true);
    assert.equal(isUuid("123E4567-E89B-12D3-A456-426614174000"), true);
  });

  it("rejects nullish, empty, or malformed values", () => {
    assert.equal(isUuid(null), false);
    assert.equal(isUuid(undefined), false);
    assert.equal(isUuid(""), false);
    assert.equal(isUuid("not-a-uuid"), false);
    assert.equal(isUuid("123e4567-e89b-12d3-a456-42661417400"), false);
  });
});

describe("isSafePathSegment", () => {
  it("accepts alphanumeric segments with hyphens and underscores", () => {
    assert.equal(isSafePathSegment("workspaces"), true);
    assert.equal(isSafePathSegment("report-jobs_2"), true);
    assert.equal(isSafePathSegment("a".repeat(100)), true);
  });

  it("rejects empty, overly long, or traversal segments", () => {
    assert.equal(isSafePathSegment(""), false);
    assert.equal(isSafePathSegment(".."), false);
    assert.equal(isSafePathSegment("a/b"), false);
    assert.equal(isSafePathSegment("a?b"), false);
    assert.equal(isSafePathSegment("a".repeat(101)), false);
  });

  it("rejects encoded slashes, backslashes, and whitespace", () => {
    assert.equal(isSafePathSegment("a%2fb"), false);
    assert.equal(isSafePathSegment("a\\b"), false);
    assert.equal(isSafePathSegment("report jobs"), false);
    assert.equal(isSafePathSegment("a#hash"), false);
  });
});
