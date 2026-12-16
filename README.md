# Temora

Temora is a multi-tenant project management application. The Next.js App Router frontend talks to Django REST Framework services through same-origin API routes (the BFF). Services keep opaque session authentication and own separate PostgreSQL databases in the local PostgreSQL cluster.

## Services

| Service | Responsibility | Local port | Database |
| --- | --- | ---: | --- |
| Identity | Registration, sign-in, sessions, email verification | 8000 | `identity` |
| Workspace | Workspaces, membership, invitations, audit retrieval, outgoing webhook configuration and delivery | 8001 | `workspace` |
| Project | Projects and boards | 8002 | `projects` |
| Issue | Issues, workflows, comments, attachments and the issue event outbox | 8003 | `issues` |
| Sprint | Sprint planning, completion, burndown, and background report jobs | 8004 | `sprints` |
| Billing | Plans, Stripe Checkout, subscriptions and entitlements | 8005 | `billing` |
| Notification | User-scoped inbox and notification event processing | 8006 | `notifications` |
| Frontend | Next.js application and authenticated BFF routes | 3000 | — |

Redis is shared by Celery and the Redis Stream event delivery paths. Compose preserves the `pgdata`, `redisdata`, and `issue_media` volumes. Report output is stored in the Sprint database.

Project, Issue, Sprint and Billing services persist domain events with their own records, then publish them to Redis Streams. Workspace Service consumes the audit events into its append-only audit table; Notification Service processes recipient notifications separately.

## Docker Compose setup (PowerShell)

Copy the sample files without overwriting any existing local environment files:

```powershell
if (-not (Test-Path -LiteralPath '.env')) {
    Copy-Item -LiteralPath '.env.example' -Destination '.env'
}
$serviceNames = @('identity-service', 'workspace-service', 'project-service', 'issue-service', 'sprint-service', 'billing-service', 'notification-service')
foreach ($serviceName in $serviceNames) {
    $examplePath = "services/$serviceName/.env.example"
    $localPath = "services/$serviceName/.env"
    if (-not (Test-Path -LiteralPath $localPath)) {
        Copy-Item -LiteralPath $examplePath -Destination $localPath
    }
}
```

Before starting, set local secrets in `.env` and the service `.env` files. Use the same PostgreSQL username and password in each service file and the root `.env`. Set a fresh `DJANGO_SECRET_KEY` for every Django service. Set the internal service keys consistently: Identity's `INTERNAL_SERVICE_KEYS_JSON` must match the service keys, Billing's `BILLING_CALLER_KEYS_JSON` must match the callers, and the Issue/Sprint internal keys must agree. Keep these files local; they are ignored by Git.

Set Stripe test credentials and test Price IDs in `services/billing-service/.env` as described below. The sample values are placeholders.

Start the stack:

```powershell
docker compose config
docker compose up --build -d
docker compose ps
```

The `database-init` service creates a missing service database without dropping or resetting existing databases. API containers apply their own migrations on startup. The issue and project event publishers, Notification worker/Beat, Workspace worker/Beat, Sprint worker/Beat, and Billing worker/Beat run as separate Compose services.

Open [http://localhost:3000](http://localhost:3000). API containers are also bound to loopback for local development. Do not run `docker compose down -v` unless you intend to remove persistent data.

## Add a small demo seed

The idempotent demo seeder adds 20 demo users, 3 workspaces, 12 projects, and 100 base issues. After configuring the local environment and starting the Identity, Workspace, Project, and Issue services, enable the development-only guard in the same PowerShell session and run:

```powershell
$env:TEMORA_ENVIRONMENT = 'development'
$env:TEMORA_SEEDING_ENABLED = 'true'
$composePlugin = 'C:\Program Files\Docker\Docker\resources\cli-plugins\docker-compose.exe'
if (Test-Path -LiteralPath $composePlugin) {
    & $composePlugin up -d --build identity workspace project issue
} else {
    docker compose up -d --build identity workspace project issue
}
.\scripts\seed_demo.ps1 -Size small -Seed 41
```

To show the generated workspaces to your own account, also pass `-AdditionalMemberId '<your-user-uuid>'`. See [development-seeding.md](docs/development-seeding.md) for identity lookup, larger seed sizes, dry runs, and generated-only cleanup. The seed does not create sprints, comments, or notifications.

## Frontend-only development

Use Node.js 22 and pnpm 11. Copy `.env.example` to `.env.local`, install dependencies, and start Next.js:

```powershell
if (-not (Test-Path -LiteralPath '.env.local')) {
    Copy-Item -LiteralPath '.env.example' -Destination '.env.local'
}
pnpm.cmd install --frozen-lockfile
pnpm.cmd dev
```

The `*_API_URL` values in `.env.local` point to local service ports. For a full local application, start the backend with Compose first.

Run frontend checks and unit tests with:

```powershell
pnpm.cmd typecheck
pnpm.cmd lint
pnpm.cmd format:check
node --experimental-strip-types --test src/lib/service-url.test.ts src/features/workspace/member-label.test.ts
```

## Stripe test mode

Billing uses Stripe Checkout in subscription mode. Configure a Stripe test secret (`sk_test_...`), the test Price IDs for Pro and Team, and Checkout success/cancel URLs in `services/billing-service/.env`. The Stripe secret and webhook secret remain server-side. The Billing container applies migrations and seeds the catalog at startup; after changing Price IDs, refresh the plan catalog with:

```powershell
docker compose exec billing python manage.py seed_plans
```

For local webhook testing, run Stripe CLI and set the displayed `whsec_...` value as `STRIPE_WEBHOOK_SECRET`:

```powershell
stripe login
stripe listen --forward-to localhost:8005/api/webhooks/stripe/
```

Restart the Billing service after changing its environment. A successful Checkout redirect is not treated as proof of payment; verified Stripe events and reconciliation update subscription access.

## Outgoing webhooks

Workspace owners and admins can add HTTPS endpoints in **Integrations → Outgoing webhooks**. Destinations must use port 443 and resolve only to public IP addresses; deliveries pin the resolved address, verify TLS against the hostname, and do not follow redirects. Delivery bodies use HMAC-SHA256 in the `X-Temora-Signature` header. Copy the signing secret when it is returned at creation; it is not returned by list or update APIs.

Supported events are issue creation, updates, assignment and status changes; comment creation; and sprint start and completion. Delivery attempts and recent outcome are retained in Workspace Service.

## Checks and tests

Frontend checks (these commands do not require PowerShell script policy changes):

```powershell
node node_modules/typescript/bin/tsc --noEmit
node node_modules/eslint/bin/eslint.js src
node node_modules/next/dist/bin/next build
```

With the stack running, check and test each Django service:

```powershell
$serviceNames = @('identity', 'workspace', 'project', 'issue', 'sprint', 'billing', 'notification')
foreach ($serviceName in $serviceNames) {
    docker compose exec $serviceName python manage.py check
    docker compose exec $serviceName python manage.py makemigrations --check --dry-run
    docker compose exec $serviceName python manage.py test
}
```

GitHub Actions runs frontend lint, typecheck and build, then Django checks, migration consistency checks and tests against PostgreSQL and Redis on pull requests and pushes to `main`. `images.yml` publishes GHCR images only after successful main-branch CI.

## Deployment workflow

No deployment host or target is configured in this repository. `deploy.yml` is a manual workflow that verifies successful CI and image publication for the selected main-branch commit before connecting over SSH. Configure the `production` GitHub environment with required reviewers and set `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_PORT`, `DEPLOY_PATH`, `DEPLOY_SSH_KEY`, and `DEPLOY_KNOWN_HOSTS` secrets. Prepare the target directory with this repository's Compose file and production environment files, and allow the target host to pull the GHCR packages. The workflow was not run as part of this implementation.

## Project layout

```text
src/                         Next.js routes, BFF handlers, and feature UI
services/                    Django services and their migrations
compose.yaml                 Local application and worker orchestration
Dockerfile                   Production standalone Next.js image
.github/workflows/           CI, image publication, and manual deployment
docs/implementation-checklist.md
docs/implementation-report.md
```
