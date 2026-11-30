"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Icon } from "@/components/shared/icon";
import { Panel } from "@/components/shared/dashboard-ui";
import { workspaceApi } from "@/features/workspace/api/client";
import { notificationApi, type NotificationItem, type NotificationPage } from "@/features/notifications/api/client";

function timestamp(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? "Unknown time" : new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(date);
}

function iconFor(type: string) {
  if (type === "mention") return "alternate_email";
  if (type === "issue_assigned") return "person_add";
  if (type.startsWith("sprint_")) return "cycle";
  return "chat_bubble_outline";
}

export function InboxPage() {
  const [workspaceId, setWorkspaceId] = useState("");
  const [data, setData] = useState<NotificationPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const selection = await workspaceApi.selected();
        if (!selection.workspace_id) throw new Error("Select a workspace to view notifications.");
        const page = await notificationApi.list(selection.workspace_id);
        if (active) {
          setWorkspaceId(selection.workspace_id);
          setData(page);
          setError("");
        }
      } catch (cause) {
        if (active) setError(cause instanceof Error ? cause.message : "Notifications could not be loaded.");
      } finally {
        if (active) setLoading(false);
      }
    };
    void load();
    const timer = window.setInterval(() => void load(), 30_000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);

  async function markRead(item: NotificationItem) {
    if (item.is_read || busy) return;
    setBusy(true);
    setError("");
    try {
      await notificationApi.markRead(workspaceId, item.id);
      setData((current) => current ? {
        ...current,
        unread_count: Math.max(0, current.unread_count - 1),
        results: current.results.map((row) => row.id === item.id ? { ...row, is_read: true } : row),
      } : current);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Notification could not be updated.");
    } finally {
      setBusy(false);
    }
  }

  async function markAllRead() {
    if (!workspaceId || busy || !data?.unread_count) return;
    setBusy(true);
    setError("");
    try {
      await notificationApi.markAllRead(workspaceId);
      setData((current) => current ? { ...current, unread_count: 0, results: current.results.map((row) => ({ ...row, is_read: true })) } : current);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Notifications could not be updated.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto max-w-5xl space-y-5 p-4 sm:p-6 lg:p-8">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[.16em] text-outline">Workspace / Notifications</p>
          <h1 className="mt-1 text-2xl font-bold">Inbox</h1>
          <p className="mt-1 text-sm text-muted">Assignments, comments, and mentions for your workspace.</p>
        </div>
        <div className="flex items-center gap-3">
          <span className="text-sm text-muted">{data?.unread_count ?? 0} unread</span>
          <button type="button" onClick={() => void markAllRead()} disabled={busy || !data?.unread_count} className="min-h-10 rounded-lg border border-border bg-white px-3 text-sm font-semibold text-foreground hover:bg-surface-low disabled:opacity-50">Mark all read</button>
        </div>
      </header>
      {error && <p role="alert" className="rounded-lg border border-red/20 bg-red/5 px-4 py-3 text-sm text-red">{error}</p>}
      <Panel>
        {loading ? (
          <p className="p-8 text-center text-sm text-muted">Loading notifications…</p>
        ) : data?.results.length ? (
          <ul className="divide-y divide-border/50">
            {data.results.map((item) => (
              <li key={item.id} className={`flex items-start gap-3 p-4 sm:p-5 ${item.is_read ? "" : "bg-accent/[.035]"}`}>
                <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-surface-low text-accent"><Icon name={iconFor(item.notification_type)} size={20} /></span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-sm font-semibold">{item.title}</h2>
                    {!item.is_read && <span className="rounded-full bg-accent px-2 py-0.5 text-[10px] font-semibold text-white">New</span>}
                  </div>
                  <p className="mt-1 text-sm leading-6 text-muted">{item.message}</p>
                  <time dateTime={item.created_at} className="mt-2 block text-xs text-outline">{timestamp(item.created_at)}</time>
                </div>
                <div className="flex shrink-0 flex-col items-end gap-2">
                  {!item.is_read && <button type="button" onClick={() => void markRead(item)} disabled={busy} className="min-h-9 rounded-lg px-2 text-xs font-semibold text-accent hover:bg-accent/5 disabled:opacity-50">Mark read</button>}
                  {item.related_resource_id && <Link href="/work-items" className="min-h-9 inline-flex items-center rounded-lg px-2 text-xs font-semibold text-muted hover:bg-surface-low">Open work</Link>}
                </div>
              </li>
            ))}
          </ul>
        ) : (
          <div className="grid min-h-64 place-items-center p-8 text-center">
            <div>
              <span className="mx-auto grid size-12 place-items-center rounded-xl bg-surface-low text-muted"><Icon name="notifications_none" size={25} /></span>
              <h2 className="mt-4 font-semibold">You’re all caught up</h2>
              <p className="mt-1 max-w-md text-sm text-muted">New issue assignments, comments, and mentions will appear here.</p>
              <Link href="/work-items" className="mt-4 inline-flex min-h-10 items-center text-sm font-semibold text-accent">View Work Items <Icon name="arrow_forward" size={16} className="ml-1" /></Link>
            </div>
          </div>
        )}
      </Panel>
      {data?.has_next && <p className="text-center text-xs text-muted">Showing the first page of notifications.</p>}
    </main>
  );
}
