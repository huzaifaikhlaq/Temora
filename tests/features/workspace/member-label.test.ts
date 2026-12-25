import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { workspaceMemberLabel } from "../../../src/features/workspace/member-label.ts";
import type { WorkspaceMember } from "../../../src/features/workspace/types.ts";

function makeMember(overrides: Partial<WorkspaceMember> = {}): WorkspaceMember {
  return {
    id: "member-1",
    workspace: "ws-1",
    user_id: "12345678-abcd-efgh-ijkl-1234567890ab",
    role: "member",
    joined_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

describe("workspaceMemberLabel", () => {
  it("prefers display_name, then full_name, name, and email", () => {
    assert.equal(
      workspaceMemberLabel(
        makeMember({
          display_name: "  Ada  ",
          full_name: "Ada Lovelace",
          name: "ada",
          email: "ada@example.com",
        }),
      ),
      "Ada",
    );

    assert.equal(
      workspaceMemberLabel(
        makeMember({
          display_name: "   ",
          full_name: "Ada Lovelace",
          name: "ada",
          email: "ada@example.com",
        }),
      ),
      "Ada Lovelace",
    );

    assert.equal(
      workspaceMemberLabel(makeMember({ name: "ada", email: "ada@example.com" })),
      "ada",
    );

    assert.equal(workspaceMemberLabel(makeMember({ email: "ada@example.com" })), "ada@example.com");
  });

  it("falls back to the first 8 characters of user_id when all name fields are empty", () => {
    assert.equal(workspaceMemberLabel(makeMember()), "Member 12345678");
  });
});
