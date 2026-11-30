"use client";

import { useCallback, useEffect, useState } from "react";
import { Icon } from "@/components/shared/icon";
import {
  DataTable,
  WorkspacePageHeader,
  WorkspacePageShell,
} from "@/components/shared/workspace-page-ui";
import { MetricCard, Panel, PanelTitle } from "@/components/shared/dashboard-ui";
import { issueApi, type Issue } from "@/features/issues/api/client";
import { projectApi, type Project } from "@/features/projects/api/client";
import { sprintApi, type Sprint } from "@/features/sprints/lib/api";
import { workspaceApi } from "@/features/workspace/api/client";
import type { WorkspaceMember } from "@/features/workspace/types";
import { useWorkspaceScope } from "@/features/workspace/hooks/workspace-scope";

const field =
  "h-9 rounded-lg border border-border bg-white px-3 text-sm outline-none focus:border-accent focus:ring-1 focus:ring-accent";
const softButton =
  "inline-flex h-9 items-center gap-2 rounded-lg border border-border bg-white px-3 text-sm font-medium text-foreground hover:bg-surface-low disabled:opacity-50";

type ReportData = {
  projects: Project[];
  issues: Issue[];
  sprints: Sprint[];
  members: WorkspaceMember[];
};

const issueStatusLabel: Record<string, string> = {
  done: "Done",
  in_progress: "In Progress",
  in_review: "In Review",
  to_do: "To Do",
  backlog: "Backlog",
};

export function ReportsPage() {
  const scope = useWorkspaceScope();
  const workspaceId = scope?.workspaceId;
  const [data, setData] = useState<ReportData>({ projects: [], issues: [], sprints: [], members: [] });
  const [period, setPeriod] = useState("Month");
  const [reportRange, setReportRange] = useState("30");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  const refresh = useCallback(() => setReloadKey((value) => value + 1), []);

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
      Promise.all([projectApi.list(workspaceId), workspaceApi.members(workspaceId)])
        .then(async ([projects, members]) => {
          const activeProjects = projects.filter((project) => !project.archived_at);
          const perProject = await Promise.all(
            activeProjects.map(async (project) => {
              const [issues, sprints] = await Promise.all([
                issueApi.list(workspaceId, project.id),
                sprintApi<Sprint[]>(`workspaces/${workspaceId}/projects/${project.id}/sprints`),
              ]);
              return { issues, sprints };
            }),
          );
          if (!current) return;
          setData({
            projects: activeProjects,
            members,
            issues: perProject.flatMap((item) => item.issues),
            sprints: perProject.flatMap((item) => item.sprints),
          });
        })
        .catch((cause: unknown) => {
          if (current) setError(cause instanceof Error ? cause.message : "Unable to load workspace reports.");
        })
        .finally(() => {
          if (current) setLoading(false);
        });
    });
    return () => {
      current = false;
    };
  }, [workspaceId, reloadKey]);

  const rangeStart = new Date();
  rangeStart.setDate(rangeStart.getDate() - Number(reportRange));
  const reportIssues = data.issues.filter((issue) => new Date(issue.updated_at) >= rangeStart);
  const closedSprints = data.sprints
    .filter((sprint) => sprint.status === "completed")
    .sort((first, second) => (first.completed_at ?? "").localeCompare(second.completed_at ?? ""))
    .slice(period === "Month" ? -4 : -8);
  const sprintVelocity = closedSprints.map((sprint) => ({ sprint, points: sprint.completed_points }));
  const averageVelocity = sprintVelocity.length
    ? Math.round(sprintVelocity.reduce((sum, item) => sum + item.points, 0) / sprintVelocity.length)
    : 0;
  const statusRows: Array<[string, number, string]> = [
    ["Done", "bg-emerald-500"],
    ["In Progress", "bg-violet-500"],
    ["In Review", "bg-amber-400"],
    ["To Do", "bg-slate-300"],
    ["Backlog", "bg-slate-200"],
  ].map(([label, color]) => [
    label,
    reportIssues.filter((issue) => (issueStatusLabel[issue.status] ?? issue.status) === label).length,
    color,
  ]);
  const membersById = new Map(data.members.map((member) => [member.user_id, member]));

  function exportTasksCsv() {
    const rows = [
      ["Key", "Summary", "Project", "Status", "Priority", "Assignee", "Due date"],
      ...reportIssues.map((issue) => [
        issue.key,
        issue.title,
        data.projects.find((project) => project.id === issue.project_id)?.name ?? "",
        issueStatusLabel[issue.status] ?? issue.status,
        issue.priority,
        membersById.get(issue.assignee_id ?? "")?.display_name ?? membersById.get(issue.assignee_id ?? "")?.full_name ?? "",
        issue.due_date ?? "",
      ]),
    ];
    const csv = rows
      .map((row) => row.map((value) => `"${String(value).replaceAll('"', '""')}"`).join(","))
      .join("\r\n");
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "temora-workspace-issues.csv";
    link.click();
    URL.revokeObjectURL(url);
    setNotice(`Exported ${reportIssues.length} workspace issues as CSV.`);
  }

  return (
    <WorkspacePageShell>
      <WorkspacePageHeader
        title="Reports & Analytics"
        subtitle="Summaries use current workspace issues, projects, and completed sprint records."
        action={
          <div className="flex gap-2">
            <label className="sr-only" htmlFor="report-range">Report date range</label>
            <select id="report-range" className={field} value={reportRange} onChange={(event) => setReportRange(event.target.value)}>
              <option value="30">Last 30 days</option>
              <option value="90">Last 90 days</option>
              <option value="365">Last year</option>
            </select>
            <button className={softButton} onClick={exportTasksCsv} disabled={loading || reportIssues.length === 0}>
              <Icon name="file_download" /> Export
            </button>
          </div>
        }
      />
      {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">{error}</p>}
      {notice && <p role="status" className="text-sm text-accent">{notice}</p>}
      {loading && <p role="status" className="text-sm text-muted">Loading workspace and sprint data…</p>}
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard label="Issues updated in range" value={String(reportIssues.length)} note={`Last ${reportRange} days`} icon="task_alt" tone="green" />
        <MetricCard label="Completed issues" value={String(reportIssues.filter((issue) => issue.status === "done").length)} note="Current workspace" icon="avg_time" tone="green" />
        <MetricCard label="Sprint velocity" value={`${averageVelocity} pts`} note={`${sprintVelocity.length} completed sprints`} icon="speed" />
        <MetricCard label="Open issues" value={String(reportIssues.filter((issue) => issue.status !== "done").length)} note="In selected range" icon="flag" tone="green" />
      </div>
      <div className="grid gap-5 xl:grid-cols-2">
        <Panel>
          <PanelTitle
            title="Sprint velocity"
            trailing={
              <select className={field} value={period} onChange={(event) => setPeriod(event.target.value)} aria-label="Sprint velocity period">
                <option>Month</option>
                <option>Quarter</option>
              </select>
            }
          />
          <div className="flex h-64 items-end gap-3 border-b border-l border-border px-4 pb-1 pt-6">
            {sprintVelocity.length ? sprintVelocity.map(({ sprint, points }) => (
              <div key={sprint.id} className="flex h-full flex-1 flex-col justify-end">
                <div className="rounded-t-md bg-accent/80" style={{ height: `${Math.max(3, Math.round((points / Math.max(averageVelocity, 1)) * 70))}%` }} />
                <span className="mt-2 truncate text-center text-[10px] text-muted">{sprint.name}</span>
              </div>
            )) : <p className="m-auto text-sm text-muted">Complete a sprint to see velocity history.</p>}
          </div>
          <div className="mt-3 flex justify-center gap-5 text-xs text-muted">
            <span>■ Completed points</span>
            <span>— Average {averageVelocity} pts</span>
          </div>
        </Panel>
        <Panel>
          <PanelTitle title="Issues by status" trailing={<button type="button" className={softButton} onClick={refresh}>Refresh</button>} />
          <div className="space-y-5 py-3">
            {statusRows.map(([name, value, color]) => (
              <div key={name}>
                <div className="mb-1 flex justify-between text-sm">
                  <span>{name}</span>
                  <strong>{value} · {reportIssues.length ? Math.round((value / reportIssues.length) * 100) : 0}%</strong>
                </div>
                <div className="h-2 rounded-full bg-surface-high">
                  <div className={`h-full rounded-full ${color}`} style={{ width: `${reportIssues.length ? Math.round((value / reportIssues.length) * 100) : 0}%` }} />
                </div>
              </div>
            ))}
          </div>
        </Panel>
        <Panel className="xl:col-span-2">
          <PanelTitle title="Project health" />
          <DataTable
            headings={["Project", "Completion", "Open issues", "Project status", "Created by"]}
            rows={data.projects.map((project) => {
              const projectIssues = data.issues.filter((issue) => issue.project_id === project.id);
              const completedCount = projectIssues.filter((issue) => issue.status === "done").length;
              const progress = projectIssues.length ? Math.round((completedCount / projectIssues.length) * 100) : 0;
              const openCount = projectIssues.length - completedCount;
              const creator = membersById.get(project.created_by);
              return [
                project.name,
                <span className="font-mono" key="progress">{progress}%</span>,
                openCount,
                <span className="rounded bg-surface-low px-2 py-1 text-xs font-semibold" key="status">{project.status.replaceAll("_", " ")}</span>,
                creator?.display_name ?? creator?.full_name ?? "Workspace member",
              ];
            })}
          />
        </Panel>
      </div>
    </WorkspacePageShell>
  );
}
