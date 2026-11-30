import json
import logging
from datetime import timedelta

import redis
from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Sprint, SprintEvent, SprintReportJob
from .services import (
    build_burndown_csv,
    build_burndown_pdf,
    build_burndown_report_data,
    build_report_markdown,
    build_report_pdf,
    store_snapshot,
)


logger = logging.getLogger(__name__)


def _render_report(sprint, report_format):
    safe_name = f"sprint-{sprint.number}"
    if report_format == SprintReportJob.Format.DATA:
        data = build_burndown_report_data(sprint)
        return (
            json.dumps(data, default=str).encode("utf-8"),
            "application/json",
            f"{safe_name}-report.json",
        )
    if report_format == SprintReportJob.Format.BURNDOWN_CSV:
        data = build_burndown_report_data(sprint)
        return (
            build_burndown_csv(sprint, data).encode("utf-8"),
            "text/csv; charset=utf-8",
            f"{safe_name}-burndown-history.csv",
        )
    if report_format == SprintReportJob.Format.BURNDOWN_PDF:
        data = build_burndown_report_data(sprint)
        return (
            build_burndown_pdf(sprint, data),
            "application/pdf",
            f"{safe_name}-burndown-report.pdf",
        )
    if report_format == SprintReportJob.Format.MARKDOWN:
        return (
            build_report_markdown(sprint).encode("utf-8"),
            "text/markdown; charset=utf-8",
            f"{safe_name}-retrospective.md",
        )
    if report_format == SprintReportJob.Format.PDF:
        return (
            build_report_pdf(sprint),
            "application/pdf",
            f"{safe_name}-retrospective.pdf",
        )
    raise ValueError("Unsupported report format")


@shared_task(bind=True, max_retries=2, name="sprints.generate_report_job")
def generate_report_job(self, job_id):
    now = timezone.now()
    with transaction.atomic():
        job = SprintReportJob.objects.select_for_update().select_related("sprint").get(pk=job_id)
        if job.status == SprintReportJob.Status.COMPLETED:
            return
        if job.status == SprintReportJob.Status.PROCESSING and job.updated_at > now - timedelta(minutes=5):
            return
        job.status = SprintReportJob.Status.PROCESSING
        job.attempts += 1
        job.error = ""
        job.save(update_fields=["status", "attempts", "error", "updated_at"])
        sprint = job.sprint

    try:
        content, content_type, filename = _render_report(sprint, job.report_format)
    except Exception as error:
        job.refresh_from_db()
        job.error = f"Report generation failed: {type(error).__name__}."
        if self.request.retries < self.max_retries:
            job.status = SprintReportJob.Status.PENDING
            job.save(update_fields=["status", "error", "updated_at"])
            raise self.retry(exc=error, countdown=30 * (2 ** self.request.retries))
        job.status = SprintReportJob.Status.FAILED
        job.save(update_fields=["status", "error", "updated_at"])
        logger.exception("Sprint report job %s failed", job_id)
        return

    job.refresh_from_db()
    job.content = content
    job.content_type = content_type
    job.filename = filename
    job.status = SprintReportJob.Status.COMPLETED
    job.error = ""
    job.completed_at = timezone.now()
    job.save(
        update_fields=[
            "content",
            "content_type",
            "filename",
            "status",
            "error",
            "completed_at",
            "updated_at",
        ]
    )


@shared_task(name="sprints.record_burndown_snapshots")
def record_burndown_snapshots():
    for sprint in Sprint.objects.filter(status=Sprint.Status.ACTIVE).iterator():
        try:
            store_snapshot(sprint)
        except Exception:
            logger.exception("Daily burndown snapshot failed for sprint %s", sprint.id)


@shared_task(name="sprints.recover_report_jobs")
def recover_report_jobs():
    stale = timezone.now() - timedelta(minutes=5)
    job_ids = list(
        SprintReportJob.objects.filter(status=SprintReportJob.Status.PENDING)
        | SprintReportJob.objects.filter(
            status=SprintReportJob.Status.PROCESSING,
            updated_at__lt=stale,
        )
    )
    for job in job_ids[:100]:
        generate_report_job.delay(str(job.id))


@shared_task(name="sprints.publish_sprint_events")
def publish_sprint_events():
    client = redis.Redis.from_url(
        settings.ISSUE_EVENTS_REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=3,
        socket_timeout=3,
    )
    published = 0
    try:
        for _ in range(100):
            with transaction.atomic():
                event = (
                    SprintEvent.objects.select_for_update(skip_locked=True)
                    .filter(published_at__isnull=True)
                    .order_by("created_at", "id")
                    .first()
                )
                if event is None:
                    break
                client.xadd(
                    settings.ISSUE_EVENTS_STREAM,
                    {
                        "event_id": str(event.id),
                        "event_type": event.event_type,
                        "occurred_at": event.created_at.isoformat(),
                        "payload": json.dumps(event.payload),
                    },
                )
                event.published_at = timezone.now()
                event.save(update_fields=["published_at"])
            published += 1
    finally:
        client.close()
    return published
