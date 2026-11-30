# FS-04 implementation checklist

## Implemented in this change

- **Tenant-scoped boards:** project-owned Board model, default-board migration, scoped CRUD, and board client integration. Files: `services/project-service/projects/models.py`, `services/project-service/projects/views.py`, `services/project-service/projects/migrations/0002_board.py`, `src/features/projects/components/project-board-page.tsx`.
- **Configurable workflows:** custom project statuses, canonical issue status mapping, backend transition checks, and keyboard-accessible board movement. Files: `services/issue-service/issues/workflow_*.py`, `services/issue-service/issues/models.py`, `services/issue-service/issues/services.py`, `src/features/projects/components/project-board-page.tsx`.
- **Issue discussions and files:** existing Issue Service comments and attachment endpoints remain the source of truth; the issue detail UI uses the authenticated APIs. Files: `services/issue-service/issues/comment_*.py`, `services/issue-service/issues/models.py`, `src/features/issues/components/issues-pages.tsx`, `src/features/issues/api/client.ts`.
- **Audit feed:** append-only workspace records cover workspace and membership changes, project create/update/archive events, issue/comment/attachment events, sprint start/completion, webhook configuration changes, and Stripe subscription changes. Billing uses a transactional outbox and Redis Stream consumer so Stripe credentials and provider IDs stay out of audit values. Files: `services/workspace-service/workspaces/models.py`, `services/workspace-service/workspaces/webhook_views.py`, `services/workspace-service/workspaces/tasks.py`, `services/project-service/projects/models.py`, `services/project-service/projects/management/commands/publish_project_events.py`, `services/issue-service/issues/events.py`, `services/sprint-service/sprints/models.py`, `services/billing-service/billing/models.py`, `services/billing-service/billing/services.py`, `services/billing-service/billing/tasks.py`.
- **Notifications:** persisted recipient-scoped inbox records, duplicate protection, issue/comment/mention and sprint event processing, and polling UI. Files: `services/notification-service/notifications/`, `src/features/notifications/components/inbox-page.tsx`, `src/components/layouts/dashboard-shell.tsx`.
- **Outgoing webhooks:** workspace configuration, one-time secret display, HMAC-SHA256 delivery, public-IP DNS pinning, redirect blocking, bounded retries and delivery records. Files: `services/workspace-service/workspaces/webhook_*.py`, `services/workspace-service/workspaces/tasks.py`, `src/features/integrations/components/integrations-page.tsx`.
- **Sprint report jobs:** persisted pending/processing/completed/failed jobs, scoped status and download endpoints, retry, worker recovery, and scheduled burndown snapshots. Files: `services/sprint-service/sprints/models.py`, `services/sprint-service/sprints/tasks.py`, `services/sprint-service/sprints/views.py`, `src/features/sprints/components/burndown-report.tsx`.
- **Live report screen:** project, issue, sprint and member data come from their APIs instead of browser demo state. File: `src/features/analytics/components/reports-page.tsx`.
- **Stripe test coverage:** stale Paddle test references were replaced with Stripe Checkout and webhook cases, including a mocked Stripe HTTP request. Files: `services/billing-service/billing/tests.py`, `services/billing-service/.env.example`.
- **Local orchestration and automation:** frontend image, safe database creation, service health checks, migration-on-start, publishers/workers/Beat, CI, GHCR publication after CI, and a manual protected deployment workflow. Files: `Dockerfile`, `.dockerignore`, `compose.yaml`, `.github/workflows/`.

## Partial or awaiting external verification

- The existing plan catalog has member, project and issue limits; it has no attachment-storage quota, so no new file-storage entitlement was added.
- Automated Django tests, system checks, migration checks and `docker compose config` could not run in this environment because Python and Docker CLIs are unavailable. The workflows are configured to run those checks in GitHub Actions.
- Docker image builds and a full Compose startup were not run locally. No deployment target or credentials were available; the manual workflow requires repository setup and protected environment approval.
- The broader application still contains demo-backed pages outside the connected FS-04 report, issue, board, audit, notification and integration flows. Those unrelated demo systems were left intact.

## Automated checks run here

- `node node_modules/typescript/bin/tsc --noEmit` — passed.
- `node node_modules/eslint/bin/eslint.js src` — passed with one pre-existing `window.location.assign()` warning in `src/components/layouts/dashboard-shell.tsx`.
- `node node_modules/next/dist/bin/next build` — passed after limiting static generation concurrency in `next.config.ts`.
- `git diff --check` — passed; Git reported normal LF-to-CRLF working-copy notices.
- Prettier parsed the Compose and GitHub Actions YAML files. `compose.yaml` has a formatting warning; Docker Compose validation was unavailable.
