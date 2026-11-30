# FS-04 Implementation Report

## Summary

The existing Temora services remain the owners of their domain data. The FS-04 screens use the existing authenticated BFF and service APIs for boards, workflows, comments, attachments, audit history, notifications, webhooks and reports. Board and report interactions persist through service APIs; notification, webhook and report work is handled by Celery and Redis. Stripe remains in test-mode configuration and its existing billing flow was not replaced.

Subscription changes now enter the Workspace audit feed through a Billing Service outbox and Redis Stream. The outbox is written alongside the subscription update, and the workspace consumer uses the event UUID as its audit deduplication key.

## Requirement verification

| Requirement | Implementation present | Verification status |
| --- | --- | --- |
| Tenant-scoped models and permissions | Existing workspace/project/issue/sprint ownership checks retained; board records are project and workspace scoped. | Frontend checks passed. Django tenant/permission suites are present but were not run locally. |
| DRF APIs and role restrictions | Service APIs scope records using authenticated identity and workspace membership. | Backend runtime checks pending; see blockers below. |
| Kanban boards | Project board APIs and persistent workflow-based columns are connected to the board UI, including keyboard movement. | TypeScript, lint and production build passed; drag/drop against running services was not available here. |
| Workflows, comments, attachments and audit | Canonical issue status remains available to sprint calculations. Existing comment/file APIs are connected. Workspace audit includes project, issue, sprint, membership, webhook configuration and subscription events. | Relevant backend tests were added or are present, but Django tests were not executed locally. |
| Notifications, webhooks and report jobs | Persisted notification inbox, signed outgoing webhook delivery with bounded retries, and scoped persistent sprint report jobs use existing Celery/Redis infrastructure. | Frontend build passed. Backend tests and running-service flows remain to be verified by CI or a Docker-capable environment. |
| Stripe Billing | Existing Checkout, webhook verification, reconciliation and entitlements retained; Stripe tests use mocked requests. Subscription changes now emit audit events. | Billing tests were updated/added but could not run locally. No real payment or Stripe request was made. |
| Docker and GitHub Actions | Compose includes the service/worker topology, safe missing-database initialization, health checks and persistent volumes. CI runs frontend and backend checks; GHCR images follow successful main CI; deployment is manual and protected. | Compose validation and image builds were unavailable locally. No deployment target was configured or contacted. |

## API endpoints

The following service routes are connected or extended; the Next.js BFF continues to proxy authenticated application requests:

- **Boards:** `GET/POST /api/workspaces/{workspace_id}/projects/{project_id}/boards/`; `GET/PATCH/DELETE /api/workspaces/{workspace_id}/projects/{project_id}/boards/{board_id}/`.
- **Workflows:** `GET/PATCH /api/workspaces/{workspace_id}/projects/{project_id}/workflow/`; `GET/POST /api/workspaces/{workspace_id}/projects/{project_id}/workflow/statuses/`; `PATCH/DELETE /api/workspaces/{workspace_id}/projects/{project_id}/workflow/statuses/{status_id}/`.
- **Comments and attachments:** issue-scoped `GET/POST /api/workspaces/{workspace_id}/projects/{project_id}/issues/{issue_id}/comments/`, `PATCH/DELETE .../comments/{comment_id}/`, `GET/POST .../issues/{issue_id}/attachments/`, and `GET/DELETE .../attachments/{attachment_id}/`.
- **Audit and webhooks:** `GET /api/workspaces/{workspace_id}/audit/`; webhook collection and detail at `/api/workspaces/{workspace_id}/webhooks/` and `/api/workspaces/{workspace_id}/webhooks/{webhook_id}/`, plus `/api/workspaces/{workspace_id}/webhooks/{webhook_id}/deliveries/`.
- **Notifications:** workspace inbox, unread count, mark-all-read and individual mark-read under `/api/workspaces/{workspace_id}/notifications/`.
- **Sprint reports:** existing `/api/sprints/{sprint_id}/report/` plus report job create/list, status, retry and download under `/api/sprints/{sprint_id}/report-jobs/`.
- **Stripe:** existing Checkout and subscription routes retained; Stripe webhook remains `/api/webhooks/stripe/`.

## Migrations

Added in this working change:

- `services/project-service/projects/migrations/0003_projectevent.py` — durable project audit event outbox.
- `services/billing-service/billing/migrations/0002_billingauditevent.py` — durable subscription audit event outbox.

Other board, workflow, notification, webhook and report migrations are already present in the repository. The migration consistency check was not run locally.

## Files changed or added

- **Configuration and docs:** `.env.example`, `README.md`, `compose.yaml`, `next.config.ts`, `docs/implementation-checklist.md`, `docs/implementation-report.md`.
- **Billing:** `services/billing-service/.env.example`, `billing/models.py`, `billing/services.py`, `billing/tasks.py`, `billing/tests.py`, `billing/views.py`, `billing/migrations/0002_billingauditevent.py`, `config/settings.py`.
- **Project and Workspace:** `services/project-service/.env.example`, `config/settings.py`, `projects/models.py`, `projects/services.py`, `projects/tests.py`, `projects/views.py`, `projects/requirements.txt`, `projects/management/commands/publish_project_events.py`, `projects/migrations/0003_projectevent.py`; `services/workspace-service/.env.example`, `config/settings.py`, `workspaces/tasks.py`, `workspaces/tests.py`, `workspaces/webhook_serializers.py`, `workspaces/webhook_views.py`.
- **Frontend:** `src/app/(auth)/confirm/page.tsx`, `src/features/analytics/components/reports-page.tsx`, `src/features/billing/components/billing-page.tsx`, `src/features/integrations/components/integrations-page.tsx`, `src/features/projects/components/projects-directory.tsx`, `src/features/settings/components/audit-preview.tsx`, `src/features/workspace/components/workspace-manager.tsx`.
- **Demo seeding:** `scripts/seed_demo.ps1` now falls back to Docker Desktop's standalone Compose plugin when `docker compose` is not registered as a CLI plugin.
- **Workspace tests:** `services/workspace-service/workspaces/tests.py` includes a subscription-event-to-audit test.
- `Dockerfile`, `.dockerignore` and `.github/workflows/{ci,images,deploy}.yml` were already present and reviewed; they are not changed by this working patch.

## Environment and service configuration

New event-stream settings are `BILLING_EVENTS_REDIS_URL`, `BILLING_EVENTS_STREAM`, `BILLING_AUDIT_CONSUMER_GROUP` and `BILLING_AUDIT_CONSUMER_NAME`; defaults are provided in the service settings and `.env.example` files. The root sample now includes `IDENTITY_API_URL`, `WORKSPACE_API_URL`, `PROJECT_API_URL`, `ISSUE_API_URL`, `SPRINT_API_URL`, `BILLING_API_URL` and `NOTIFICATION_API_URL`. The local setup also uses root and per-service PostgreSQL credentials, Django/internal service keys, Redis/Celery URLs, Stripe test keys and test Price IDs. Do not commit populated `.env` files.

Compose runs PostgreSQL, Redis, the seven Django APIs, the Next.js frontend, and the configured Celery workers/Beat processes and event publishers. Existing `pgdata`, `redisdata` and issue media volumes are preserved. Reports are stored in the Sprint database.

The Compose service added in this working change is `project-event-publisher`. The frontend Dockerfile, safe `database-init`, other workers/publishers, and the CI, image-publication and manual deployment workflows were already in the repository and were reviewed rather than recreated.

## Checks run

- `node node_modules/typescript/bin/tsc --noEmit` — passed.
- `node node_modules/eslint/bin/eslint.js src` — passed with one existing `window.location.assign()` warning in `src/components/layouts/dashboard-shell.tsx`.
- `node node_modules/next/dist/bin/next build` — passed after limiting static generation concurrency.
- `git diff --check` — passed.
- Prettier parsed the Compose and GitHub Actions YAML files; `compose.yaml` reports formatting differences.

Python and Docker CLIs are not installed in this environment. Therefore Django tests, `manage.py check`, `makemigrations --check`, `docker compose config`, container builds and an end-to-end Compose run were not executed. The CI workflow is configured to run frontend checks and, for each Django service, system checks, migration consistency checks, migrations and tests against PostgreSQL and Redis.

## Manual setup and commands

1. Copy `.env.example` and each service `.env.example` only when its destination `.env` does not already exist. Set distinct Django secrets, matching internal service keys, shared PostgreSQL credentials and local API URLs.
2. For Billing, set a Stripe test secret, Pro/Team test Price IDs and local Checkout return URLs. Run Stripe CLI forwarding to `localhost:8005/api/webhooks/stripe/`, then set the displayed webhook signing secret and restart Billing.
3. Run `docker compose config`, then `docker compose up --build -d`, and inspect with `docker compose ps`. Never use `docker compose down -v` for routine cleanup.
4. GitHub deployment requires a protected `production` environment plus `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_PORT`, `DEPLOY_PATH`, `DEPLOY_SSH_KEY` and `DEPLOY_KNOWN_HOSTS` secrets. The deploy workflow accepts a full commit SHA and verifies successful CI and image publication first.

For the small development seed, start `identity`, `workspace`, `project` and `issue` with `TEMORA_ENVIRONMENT=development` and `TEMORA_SEEDING_ENABLED=true`, then run `.\scripts\seed_demo.ps1 -Size small -Seed 41`. This seed was not run in this environment: the Docker engine pipe denied access, Compose variables were missing from the root `.env`, and service PostgreSQL credentials differed. Set up the existing local environment files first; they were left untouched.

Frontend-only checks from PowerShell:

```powershell
node node_modules/typescript/bin/tsc --noEmit
node node_modules/eslint/bin/eslint.js src
node node_modules/next/dist/bin/next build
```

With Compose running, check and test each Django service:

```powershell
$serviceNames = @('identity', 'workspace', 'project', 'issue', 'sprint', 'billing', 'notification')
foreach ($serviceName in $serviceNames) {
    docker compose exec $serviceName python manage.py check
    docker compose exec $serviceName python manage.py makemigrations --check --dry-run
    docker compose exec $serviceName python manage.py test
}
```

## Remaining verification

- Run the backend suites and migration consistency checks in CI or on a host with Python, PostgreSQL and Redis.
- Run `docker compose config`, build all images and exercise board movement, notification delivery, webhook delivery and report downloads against running services.
- Configure GitHub environment/secrets before using the manual deployment workflow. No server or deployment was selected here.
- The current plan catalog has member, project and issue limits but no attachment-storage quota. No separate storage limit was added.
