"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Icon } from "@/components/shared/icon";
import { MetricCard, Panel, PanelTitle } from "@/components/shared/dashboard-ui";
import { workspaceApi, type AuditRecord } from "@/features/workspace/api/client";
import { useWorkspaceScope } from "@/features/workspace/hooks/workspace-scope";

const formatDate = new Intl.DateTimeFormat(undefined, {
  dateStyle: "medium",
  timeStyle: "short",
});

function downloadCsv(events: AuditRecord[]) {
  const quote = (value: string) => `"${value.replaceAll('"', '""')}"`;
  const csv = [
    ["Date", "Action", "Actor ID", "Resource type", "Resource ID", "Project ID"].map(quote).join(","),
    ...events.map((event) =>
      [event.created_at, event.action, event.actor_id, event.resource_type, event.resource_id, event.project_id ?? ""].map(quote).join(","),
    ),
  ].join("\r\n");
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = "temora-audit-logs.csv";
  anchor.click();
  URL.revokeObjectURL(url);
}

export function AuditPreview() {
  const scope = useWorkspaceScope();
  const workspaceId = scope?.workspaceId;
  const [events, setEvents] = useState<AuditRecord[]>([]);
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("all");
  const [rangeDays, setRangeDays] = useState("30");
  const [offset, setOffset] = useState(0);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const refresh = useCallback(() => setRefreshKey((value) => value + 1), []);

  useEffect(() => {
    let current = true;
    queueMicrotask(() => {
      if (!current) return;
      if (!workspaceId) {
        setLoading(false);
        return;
      }
      setLoading(true);
      setError("");
      const params = new URLSearchParams({ limit: "50", offset: String(offset) });
      if (category !== "all") params.set("resource_type", category);
      workspaceApi
        .audit(workspaceId, params.toString())
        .then((page) => {
          if (!current) return;
          setEvents((currentEvents) => (offset === 0 ? page.results : [...currentEvents, ...page.results]));
          setTotal(page.count);
        })
        .catch((cause: unknown) => {
          if (current) setError(cause instanceof Error ? cause.message : "Unable to load audit records.");
        })
        .finally(() => {
          if (current) setLoading(false);
        });
    });
    return () => {
      current = false;
    };
  }, [workspaceId, category, offset, refreshKey]);

  const filteredEvents = useMemo(() => {
    const minDate = new Date();
    minDate.setDate(minDate.getDate() - Number(rangeDays));
    const term = query.trim().toLowerCase();
    return events.filter((event) => {
      const date = new Date(event.created_at);
      const searchable = `${event.actor_id} ${event.action} ${event.resource_type} ${event.resource_id} ${event.project_id ?? ""}`.toLowerCase();
      return date >= minDate && (!term || searchable.includes(term));
    });
  }, [events, rangeDays, query]);

  function changeCategory(value: string) {
    setCategory(value);
    setOffset(0);
    setEvents([]);
  }

  return (
    <main className="mx-auto max-w-[1500px] space-y-5 p-4 sm:p-6 lg:p-8">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="mb-1 text-xs font-semibold uppercase tracking-[.16em] text-outline">Security / Workspace</p>
          <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">Audit logs</h1>
          <p className="mt-1 max-w-3xl text-sm text-muted">Read-only records of workspace changes and issue events.</p>
        </div>
        <div className="flex gap-2">
          <button type="button" onClick={() => downloadCsv(filteredEvents)} disabled={filteredEvents.length === 0} className="inline-flex h-9 items-center gap-2 rounded-lg border border-border bg-white px-3 text-sm font-medium disabled:opacity-50">
            <Icon name="download" /> Export visible records
          </button>
          <button type="button" onClick={refresh} className="inline-flex h-9 items-center gap-2 rounded-lg border border-border bg-white px-3 text-sm font-medium">
            <Icon name="refresh" /> Refresh
          </button>
        </div>
      </header>

      {error && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">{error}</p>}

      <div className="grid gap-3 sm:grid-cols-2">
        <MetricCard label="Audit records" value={String(total)} note="For the selected resource type" icon="history" />
        <MetricCard label="Visible after filters" value={String(filteredEvents.length)} note="Loaded records in the selected date range" icon="filter_list" tone="green" />
      </div>

      <Panel>
        <PanelTitle title="Workspace activity" />
        <div className="mb-4 flex flex-wrap gap-2">
          <label className="sr-only" htmlFor="audit-search">Search audit records</label>
          <input
            id="audit-search"
            name="search"
            className="h-9 min-w-52 rounded-lg border border-border bg-white px-3 text-sm"
            placeholder="Search actor, action, or resource"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
          <label className="sr-only" htmlFor="audit-category">Resource type</label>
          <select id="audit-category" name="resource_type" value={category} onChange={(event) => changeCategory(event.target.value)} className="h-9 rounded-lg border border-border bg-white px-3 text-sm">
            <option value="all">All resource types</option>
            <option value="workspace">Workspace</option>
            <option value="membership">Membership</option>
            <option value="issue">Issue</option>
            <option value="comment">Comment</option>
            <option value="webhook">Webhook</option>
          </select>
          <label className="sr-only" htmlFor="audit-range">Date range</label>
          <select id="audit-range" name="range_days" value={rangeDays} onChange={(event) => setRangeDays(event.target.value)} className="h-9 rounded-lg border border-border bg-white px-3 text-sm">
            <option value="7">Last 7 days</option>
            <option value="30">Last 30 days</option>
            <option value="365">Last 12 months</option>
          </select>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[760px] text-left text-sm">
            <thead>
              <tr className="border-b border-border text-xs uppercase tracking-wide text-outline">
                {["Date", "Actor ID", "Action", "Resource", "Project"].map((title) => <th key={title} scope="col" className="px-3 py-3 font-medium">{title}</th>)}
              </tr>
            </thead>
            <tbody>
              {filteredEvents.map((event) => (
                <tr key={event.id} className="border-b border-border/70 last:border-0">
                  <td className="whitespace-nowrap px-3 py-3 text-xs text-muted"><time dateTime={event.created_at}>{formatDate.format(new Date(event.created_at))}</time></td>
                  <td className="max-w-48 truncate px-3 py-3 font-mono text-xs" title={event.actor_id}>{event.actor_id}</td>
                  <td className="px-3 py-3">{event.action}</td>
                  <td className="max-w-64 truncate px-3 py-3" title={`${event.resource_type}:${event.resource_id}`}>{event.resource_type} · {event.resource_id}</td>
                  <td className="px-3 py-3 font-mono text-xs">{event.project_id ?? "—"}</td>
                </tr>
              ))}
              {!loading && filteredEvents.length === 0 && (
                <tr><td colSpan={5} className="px-3 py-8 text-center text-sm text-muted">No audit records match these filters.</td></tr>
              )}
              {loading && events.length === 0 && (
                <tr><td colSpan={5} role="status" className="px-3 py-8 text-center text-sm text-muted">Loading audit records…</td></tr>
              )}
            </tbody>
          </table>
        </div>
        {events.length < total && !loading && (
          <button type="button" className="mt-4 inline-flex h-9 items-center rounded-lg border border-border bg-white px-3 text-sm" onClick={() => setOffset(events.length)}>
            Load more
          </button>
        )}
      </Panel>
    </main>
  );
}
