import type { WorkspaceMember } from "./types";

/**
 * Format a human-readable label for a workspace member, falling back to a short user ID.
 */
export function workspaceMemberLabel(member: WorkspaceMember): string {
  const displayName =
    member.display_name?.trim() ||
    member.full_name?.trim() ||
    member.name?.trim() ||
    member.email?.trim();

  return displayName || "Member " + member.user_id.slice(0, 8);
}
