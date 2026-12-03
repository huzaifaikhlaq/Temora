import uuid

from django.db import models
from django.utils import timezone


class NotificationEvent(models.Model):

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSED = "processed", "Processed"
        FAILED = "failed", "Failed"

    event_id = models.CharField(max_length=100, primary_key=True)
    event_type = models.CharField(max_length=100)
    payload = models.JSONField(default=dict)
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now, db_index=True)
    last_error = models.CharField(max_length=200, blank=True, default="")
    processed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Notification(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace_id = models.UUIDField(db_index=True)
    recipient_id = models.UUIDField(db_index=True)
    actor_id = models.UUIDField(null=True, blank=True)
    notification_type = models.CharField(max_length=50)
    title = models.CharField(max_length=180)
    message = models.CharField(max_length=500)
    related_resource_id = models.UUIDField(null=True, blank=True)
    event_id = models.CharField(max_length=100)
    is_read = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["event_id", "recipient_id", "notification_type"],
                name="unique_notification_event_recipient_type",
            ),
        ]
        indexes = [
            models.Index(
                fields=["workspace_id", "recipient_id", "is_read", "-created_at"],
                name="notification_user_inbox_idx",
            )
        ]


class NotificationCursor(models.Model):
    name = models.CharField(max_length=80, primary_key=True)
    last_stream_id = models.CharField(max_length=64, default="0-0")
    updated_at = models.DateTimeField(auto_now=True)
