# Folder Structure Guide

This document summarizes the repository layout across the Next.js frontend and Django microservices.

## Root Layout

```text
Temora/
├── .github/workflows/       # GitHub Actions CI workflows
├── docs/                    # Architecture guides, checklists, and reports
├── gateway/                 # Gateway configuration
├── infra/                   # Infrastructure configuration
├── public/                  # Static frontend assets
├── scripts/                 # PowerShell & Python helper scripts (e.g., demo seeding)
├── services/                # Independent Django REST Framework microservices
├── src/                     # Next.js App Router frontend & BFF API routes
└── tests/                   # Frontend unit tests (run via `pnpm test`)
```

## Frontend (`src/` & `tests/`)

```text
src/
├── app/                     # Next.js App Router pages, layouts, and BFF API routes
│   └── api/                 # Same-origin proxy routes to Django services
├── components/              # Shared UI and layout components
├── config/                  # App configuration
├── constants/               # Shared frontend constants
├── features/                # Domain feature modules (billing, issues, projects, sprints, workspace, etc.)
├── hooks/                   # Shared React hooks
└── lib/                     # Shared BFF fetch helpers, URL normalization, validation, cookies, error parsing

tests/
├── features/                # Feature utility unit tests
└── lib/                     # Shared library unit tests
```

Run frontend checks:

```powershell
pnpm typecheck
pnpm lint
pnpm test
```

## Backend Microservices (`services/<service>/<app>/`)

Each Django service follows a consistent internal layout:

```text
services/<service-name>/
├── config/                  # Django settings, URLs, WSGI/ASGI, Celery app
├── <app>/
│   ├── management/commands/ # Thin Django CLI command entry points (`seed_demo`, `seed_plans`, workers)
│   ├── migrations/          # Database schema migrations
│   ├── seeders/             # Reusable database seeding modules (`demo.py`, `plans.py`)
│   ├── tests/               # Organized test suite package (`__init__.py`, `test_*.py`)
│   ├── authentication.py
│   ├── models.py
│   ├── permissions.py
│   ├── serializers.py
│   ├── services.py
│   ├── urls.py
│   └── views.py
├── manage.py
└── requirements.txt
```

Run backend checks inside a service directory:

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```
