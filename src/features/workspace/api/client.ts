import { extractErrorDetail } from "@/lib/api-error";

import type { Workspace, WorkspaceMember, WorkspaceInvitation, WorkspaceRole } from "../types";

export interface WorkspaceWebhook {
  id: string;
  endpoint_url: string;
  subscribed_events: string[];
  enabled: boolean;
  created_at: string;
  updated_at: string;
  delivery_summary: null | {
    status: "pending" | "delivering" | "delivered" | "failed";
    response_status: number | null;
    created_at: string;
  };
}

export interface WorkspaceWebhookCreate extends WorkspaceWebhook {
  signing_secret: string;
}

export interface AuditRecord {
  id: string;
  workspace_id: string;
  project_id: string | null;
  actor_id: string;
  action: string;
  resource_type: string;
  resource_id: string;
  previous_values: Record<string, unknown>;
  new_values: Record<string, unknown>;
  created_at: string;
}

export interface AuditPage {
  count: number;
  next: string | null;
  previous: string | null;
  results: AuditRecord[];
}

const BASE = "/api/workspace";

async function request<T>(path: string, method = "GET", data?: unknown): Promise<T> {
  const response = await fetch(`${BASE}/${path}`, {
    method,
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
    },
    body: data === undefined ? undefined : JSON.stringify(data),
    cache: "no-store",
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: "Request failed" }));

    throw new Error(extractErrorDetail(error, JSON.stringify(error)));
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return response.json() as Promise<T>;
}

/**
 * Client-side BFF helpers for workspaces, members, invitations, webhooks, and audit logs.
 */
export const workspaceApi = {
  list: () => request<Workspace[]>("workspaces"),

  create: (name: string) => request<Workspace>("workspaces", "POST", { name }),

  get: (id: string) => request<Workspace>(`workspaces/${id}`),

  update: (id: string, name: string) => request<Workspace>(`workspaces/${id}`, "PATCH", { name }),

  remove: (id: string) => request<void>(`workspaces/${id}`, "DELETE"),

  members: (id: string) => request<WorkspaceMember[]>(`workspaces/${id}/members`),

  updateRole: (workspaceId: string, memberId: string, role: Exclude<WorkspaceRole, "owner">) =>
    request<WorkspaceMember>(`workspaces/${workspaceId}/members/${memberId}`, "PATCH", { role }),

  removeMember: (workspaceId: string, memberId: string) =>
    request<void>(`workspaces/${workspaceId}/members/${memberId}`, "DELETE"),

  invitations: (id: string) => request<WorkspaceInvitation[]>(`workspaces/${id}/invitations`),

  invite: (id: string, email: string, role: "admin" | "member" | "viewer") =>
    request<WorkspaceInvitation>(`workspaces/${id}/invitations`, "POST", { email, role }),

  revokeInvitation: (workspaceId: string, invitationId: string) =>
    request<void>(`workspaces/${workspaceId}/invitations/${invitationId}`, "DELETE"),

  acceptInvitation: (token: string) =>
    request<WorkspaceMember>("invitations/accept", "POST", { token }),

  select: (workspace_id: string) =>
    request<{ workspace_id: string }>("selection", "POST", { workspace_id }),

  selected: () => request<{ workspace_id: string | null }>("selection"),

  leave: (id: string) => request<void>(`workspaces/${id}/leave`, "POST", {}),

  audit: (id: string, query = "") =>
    request<AuditPage>(`workspaces/${id}/audit${query ? `?${query}` : ""}`),

  webhooks: (id: string) => request<WorkspaceWebhook[]>(`workspaces/${id}/webhooks`),

  createWebhook: (id: string, data: Pick<WorkspaceWebhook, "endpoint_url" | "subscribed_events">) =>
    request<WorkspaceWebhookCreate>(`workspaces/${id}/webhooks`, "POST", data),

  updateWebhook: (workspaceId: string, webhookId: string, data: Partial<Pick<WorkspaceWebhook, "endpoint_url" | "subscribed_events" | "enabled">>) =>
    request<WorkspaceWebhook>(`workspaces/${workspaceId}/webhooks/${webhookId}`, "PATCH", data),

  deleteWebhook: (workspaceId: string, webhookId: string) =>
    request<void>(`workspaces/${workspaceId}/webhooks/${webhookId}`, "DELETE"),
};
