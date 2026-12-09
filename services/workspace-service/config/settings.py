import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def required(name):
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"{name} is required")
    return value


SECRET_KEY = required("DJANGO_SECRET_KEY")
DEBUG = os.getenv("DEBUG", "false").lower() == "true"

ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv(
        "ALLOWED_HOSTS",
        "localhost,127.0.0.1,workspace"
    ).split(",")
    if host.strip()
]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "rest_framework",
    "workspaces",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("POSTGRES_DB", "workspace"),
        "USER": required("POSTGRES_USER"),
        "PASSWORD": required("POSTGRES_PASSWORD"),
        "HOST": os.getenv("POSTGRES_HOST", "postgres"),
        "PORT": os.getenv("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": 60,
        "OPTIONS": {
            "sslmode": os.getenv("POSTGRES_SSLMODE", "prefer"),
        },
    }
}

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "workspaces.authentication.IdentityAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
}

ISSUE_EVENTS_REDIS_URL = os.getenv(
    "ISSUE_EVENTS_REDIS_URL",
    "redis://redis:6379/0",
)
ISSUE_EVENTS_STREAM = os.getenv(
    "ISSUE_EVENTS_STREAM",
    "temora:events:issues",
)
PROJECT_EVENTS_STREAM = os.getenv(
    "PROJECT_EVENTS_STREAM",
    "temora:events:projects",
)
BILLING_EVENTS_REDIS_URL = os.getenv(
    "BILLING_EVENTS_REDIS_URL",
    ISSUE_EVENTS_REDIS_URL,
)
BILLING_EVENTS_STREAM = os.getenv(
    "BILLING_EVENTS_STREAM",
    "temora:events:billing",
)
WEBHOOK_CONSUMER_GROUP = os.getenv("WEBHOOK_CONSUMER_GROUP", "workspace-webhooks")
WEBHOOK_CONSUMER_NAME = os.getenv("WEBHOOK_CONSUMER_NAME", "workspace-webhook-worker")
PROJECT_AUDIT_CONSUMER_GROUP = os.getenv("PROJECT_AUDIT_CONSUMER_GROUP", "workspace-project-audit")
PROJECT_AUDIT_CONSUMER_NAME = os.getenv("PROJECT_AUDIT_CONSUMER_NAME", "workspace-project-audit-worker")
BILLING_AUDIT_CONSUMER_GROUP = os.getenv("BILLING_AUDIT_CONSUMER_GROUP", "workspace-billing-audit")
BILLING_AUDIT_CONSUMER_NAME = os.getenv("BILLING_AUDIT_CONSUMER_NAME", "workspace-billing-audit-worker")
CELERY_BEAT_SCHEDULE = {
    "process-issue-events-for-audit-and-webhooks": {
        "task": "workspaces.process_issue_events",
        "schedule": 5.0,
    },
    "recover-pending-webhook-deliveries": {
        "task": "workspaces.recover_webhook_deliveries",
        "schedule": 60.0,
    },
    "process-project-events-for-audit": {
        "task": "workspaces.process_project_events",
        "schedule": 5.0,
    },
    "process-billing-events-for-audit": {
        "task": "workspaces.process_billing_events",
        "schedule": 5.0,
    },
}

IDENTITY_API_URL = required("IDENTITY_API_URL").rstrip("/")
SERVICE_ID = "workspace-service"
INTERNAL_SERVICE_KEY = required("INTERNAL_SERVICE_KEY")

FRONTEND_URL = required("FRONTEND_URL").rstrip("/")

EMAIL_BACKEND = os.getenv(
    "EMAIL_BACKEND",
    "django.core.mail.backends.console.EmailBackend",
)
DEFAULT_FROM_EMAIL = os.getenv(
    "DEFAULT_FROM_EMAIL",
    "no-reply@temora.local",
)
EMAIL_HOST = os.getenv("EMAIL_HOST", "")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.getenv(
    "EMAIL_USE_TLS", "true"
).lower() == "true"

CELERY_BROKER_URL = os.getenv(
    "CELERY_BROKER_URL", "redis://redis:6379/1"
)
CELERY_TASK_DEFAULT_QUEUE = "workspace"
CELERY_RESULT_BACKEND = None
CELERY_TASK_IGNORE_RESULT = True
CELERY_TASK_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True

INVITATION_HOURS = 72

USE_TZ = True
TIME_ZONE = "UTC"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

SECURE_CONTENT_TYPE_NOSNIFF = True
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
