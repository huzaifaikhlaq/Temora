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
        "localhost,127.0.0.1,sprint",
    ).split(",")
    if host.strip()
]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "rest_framework",
    "sprints",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": required("POSTGRES_DB"),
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
        "sprints.authentication.IdentityAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
}

IDENTITY_API_URL = required("IDENTITY_API_URL").rstrip("/")
WORKSPACE_API_URL = required("WORKSPACE_API_URL").rstrip("/")
PROJECT_API_URL = required("PROJECT_API_URL").rstrip("/")
ISSUE_API_URL = required("ISSUE_API_URL").rstrip("/")

SERVICE_ID = "sprint-service"
INTERNAL_SERVICE_KEY = required("INTERNAL_SERVICE_KEY")

OLLAMA_API_URL = os.getenv("OLLAMA_API_URL", "").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "phi4-mini")

USE_TZ = True
TIME_ZONE = "UTC"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

SECURE_CONTENT_TYPE_NOSNIFF = True

CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", "redis://redis:6379/4")
CELERY_TASK_DEFAULT_QUEUE = "sprints"
ISSUE_EVENTS_REDIS_URL = os.getenv("ISSUE_EVENTS_REDIS_URL", "redis://redis:6379/0")
ISSUE_EVENTS_STREAM = os.getenv("ISSUE_EVENTS_STREAM", "temora:events:issues")
CELERY_RESULT_BACKEND = None
CELERY_TASK_IGNORE_RESULT = True
CELERY_TASK_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_TIMEZONE = "UTC"
CELERY_BEAT_SCHEDULE = {
    "daily-active-sprint-burndown-snapshots": {
        "task": "sprints.record_burndown_snapshots",
        "schedule": 86400.0,
    },
    "recover-sprint-report-jobs": {
        "task": "sprints.recover_report_jobs",
        "schedule": 60.0,
    },
    "publish-pending-sprint-events": {
        "task": "sprints.publish_sprint_events",
        "schedule": 5.0,
    },
}
