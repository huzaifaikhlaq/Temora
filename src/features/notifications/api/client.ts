import { extractErrorDetail } from "@/lib/api-error";

export interface NotificationItem {
  id: string;
  workspace_id: string;
  recipient_id: string;
  actor_id: string | null;
  notification_type: string;
  title: string;
  message: string;
  related_resource_id: string | null;
  is_read: boolean;
  created_at: string;
}

export interface NotificationPage {
  count: number;
  unread_count: number;
  page: number;
  has_next: boolean;
  results: NotificationItem[];
}

async function request<T>(url: string, method = "GET"): Promise<T> {
  const response = await fetch(url, { method, credentials: "same-origin", cache: "no-store" });
  const data = await response.json().catch(() => ({ detail: "Invalid response" }));
  if (!response.ok) throw new Error(extractErrorDetail(data, JSON.stringify(data)));
  return data as T;
}

const base = (workspaceId: string) => `/api/notification/workspaces/${workspaceId}/notifications`;

/**
 * Client-side BFF helpers for workspace notification inbox actions.
 */
export const notificationApi = {
  list: (workspaceId: string, page = 1) => request<NotificationPage>(`${base(workspaceId)}?page=${page}`),
  unreadCount: async (workspaceId: string) => (await request<{ unread_count: number }>(`${base(workspaceId)}/unread-count`)).unread_count,
  markRead: (workspaceId: string, notificationId: string) => request<NotificationItem>(`${base(workspaceId)}/${notificationId}/read`, "PATCH"),
  markAllRead: (workspaceId: string) => request<{ updated: number }>(`${base(workspaceId)}/read-all`, "POST"),
};
