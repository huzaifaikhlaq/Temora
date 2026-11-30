"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Icon } from "@/components/shared/icon";
import {
  WorkspacePageHeader,
  WorkspacePageShell,
} from "@/components/shared/workspace-page-ui";
import { MetricCard, Panel, PanelTitle } from "@/components/shared/dashboard-ui";
import {
  workspaceApi,
  type WorkspaceWebhook,
} from "@/features/workspace/api/client";
import { useWorkspaceScope } from "@/features/workspace/hooks/workspace-scope";

const webhookEvents = [
  ["issue.created", "Issue created"],
  ["issue.updated", "Issue updated"],
  ["issue.assigned", "Issue assigned"],
  ["issue.status_changed", "Issue status changed"],
  ["comment.created", "Comment created"],
  ["sprint.started", "Sprint started"],
  ["sprint.completed", "Sprint completed"],
] as const;

const inputClass =
  "h-10 w-full rounded-lg border border-border bg-white px-3 text-sm outline-none focus:border-accent focus:ring-1 focus:ring-accent";
const buttonClass =
  "inline-flex h-9 items-center gap-2 rounded-lg bg-accent px-3 text-sm font-semibold text-white hover:bg-accent-strong disabled:cursor-not-allowed disabled:opacity-50";
const secondaryButtonClass =
  "inline-flex h-9 items-center gap-2 rounded-lg border border-border bg-white px-3 text-sm font-medium text-foreground hover:bg-surface-low disabled:opacity-50";

export function IntegrationsPage() {
  const scope = useWorkspaceScope();
  const workspaceId = scope?.workspaceId;
  const [webhooks, setWebhooks] = useState<WorkspaceWebhook[]>([]);
  const [endpoint, setEndpoint] = useState("");
  const [selectedEvents, setSelectedEvents] = useState<string[]>(["issue.created"]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [secret, setSecret] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  const reload = useCallback(() => setReloadKey((value) => value + 1), []);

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
      workspaceApi
        .webhooks(workspaceId)
        .then((data) => {
          if (current) setWebhooks(data);
        })
        .catch((cause: unknown) => {
          if (current) setError(cause instanceof Error ? cause.message : "Unable to load webhooks.");
        })
        .finally(() => {
          if (current) setLoading(false);
        });
    });
    return () => {
      current = false;
    };
  }, [workspaceId, reloadKey]);

  async function createWebhook(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workspaceId || busy) return;
    setBusy(true);
    setError("");
    try {
      const created = await workspaceApi.createWebhook(workspaceId, {
        endpoint_url: endpoint.trim(),
        subscribed_events: selectedEvents,
      });
      setSecret(created.signing_secret);
      setEndpoint("");
      setSelectedEvents(["issue.created"]);
      reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to create the webhook.");
    } finally {
      setBusy(false);
    }
  }

  async function toggleWebhook(webhook: WorkspaceWebhook) {
    if (!workspaceId) return;
    setBusy(true);
    setError("");
    try {
      await workspaceApi.updateWebhook(workspaceId, webhook.id, { enabled: !webhook.enabled });
      reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to update the webhook.");
    } finally {
      setBusy(false);
    }
  }

  async function removeWebhook(webhook: WorkspaceWebhook) {
    if (!workspaceId) return;
    setBusy(true);
    setError("");
    try {
      await workspaceApi.deleteWebhook(workspaceId, webhook.id);
      reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to delete the webhook.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <WorkspacePageShell>
      <WorkspacePageHeader
        title="Outgoing webhooks"
        subtitle="Send signed issue and sprint events to endpoints your workspace controls."
      />
      {error && (
        <p role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">
          {error}
        </p>
      )}
      {secret && (
        <section className="rounded-xl border border-emerald-300 bg-emerald-50 p-4 text-sm text-emerald-950" aria-label="Webhook signing secret">
          <div className="flex items-start justify-between gap-4">
            <div>
              <h2 className="font-semibold">Copy this signing secret now</h2>
              <p className="mt-1">It is shown only once. Verify each delivery using HMAC-SHA256 over the raw request body.</p>
              <code className="mt-2 block break-all rounded bg-white/80 p-2">{secret}</code>
            </div>
            <button type="button" className={secondaryButtonClass} onClick={() => setSecret("")}>
              Dismiss
            </button>
          </div>
        </section>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <MetricCard label="Configured webhooks" value={String(webhooks.length)} note="This workspace" icon="webhook" tone="green" />
        <MetricCard label="Enabled endpoints" value={String(webhooks.filter((webhook) => webhook.enabled).length)} note="Receiving subscribed events" icon="sync_alt" />
      </div>
      <Panel>
        <PanelTitle title="Add a webhook endpoint" />
        <form className="space-y-4" onSubmit={createWebhook}>
          <div>
            <label htmlFor="webhook-endpoint" className="mb-1 block text-sm font-medium">HTTPS endpoint</label>
            <input
              id="webhook-endpoint"
              name="endpoint_url"
              type="url"
              required
              maxLength={2048}
              pattern="https://.+"
              autoComplete="url"
              placeholder="https://hooks.example.com/temora"
              className={inputClass}
              value={endpoint}
              onChange={(event) => setEndpoint(event.target.value)}
            />
          </div>
          <fieldset className="rounded-lg border border-border p-3">
            <legend className="px-1 text-sm font-medium">Events</legend>
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {webhookEvents.map(([value, label]) => (
                <label key={value} className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    name="subscribed_events"
                    value={value}
                    checked={selectedEvents.includes(value)}
                    onChange={(event) =>
                      setSelectedEvents((current) =>
                        event.target.checked
                          ? [...current, value]
                          : current.filter((item) => item !== value),
                      )
                    }
                  />
                  {label}
                </label>
              ))}
            </div>
          </fieldset>
          <button type="submit" className={buttonClass} disabled={busy || loading || !workspaceId || selectedEvents.length === 0}>
            <Icon name="add" /> Create webhook
          </button>
        </form>
      </Panel>
      <Panel>
        <PanelTitle title="Webhook endpoints" trailing={<button type="button" onClick={reload} className={secondaryButtonClass}>Refresh</button>} />
        {loading ? (
          <p role="status" className="py-8 text-center text-sm text-muted">Loading workspace webhooks…</p>
        ) : webhooks.length === 0 ? (
          <p className="py-8 text-center text-sm text-muted">No webhook endpoints are configured.</p>
        ) : (
          <div className="space-y-3">
            {webhooks.map((webhook) => (
              <article key={webhook.id} className="rounded-xl border border-border p-4">
                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div className="min-w-0 flex-1">
                    <h3 className="break-all font-semibold">{webhook.endpoint_url}</h3>
                    <p className="mt-1 text-xs text-muted">{webhook.subscribed_events.join(" · ")}</p>
                    <p className="mt-2 text-xs text-muted">
                      Latest delivery: {webhook.delivery_summary?.status ?? "No deliveries"}
                      {webhook.delivery_summary?.response_status ? ` · HTTP ${webhook.delivery_summary.response_status}` : ""}
                    </p>
                  </div>
                  <div className="flex gap-2">
                    <button type="button" className={secondaryButtonClass} disabled={busy} onClick={() => void toggleWebhook(webhook)}>
                      {webhook.enabled ? "Disable" : "Enable"}
                    </button>
                    <button type="button" className={secondaryButtonClass} disabled={busy} onClick={() => void removeWebhook(webhook)}>
                      Delete
                    </button>
                  </div>
                </div>
              </article>
            ))}
          </div>
        )}
      </Panel>
    </WorkspacePageShell>
  );
}
