import json
import uuid
from datetime import timedelta

import redis
from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Notification, NotificationCursor, NotificationEvent


def event_notifications(event_id, event_type, payload):
    workspace_id = payload.get("workspace_id")
    if not workspace_id:
        return []
    actor_id = payload.get("actor_id") or payload.get("author_id")
    issue_id = payload.get("issue_id")
    key = payload.get("issue_key", "an issue")
    result = []

    if event_type == "issue.assigned" and payload.get("assignee_id"):
        result.append(
            (
                payload["assignee_id"],
                "issue_assigned",
                "Issue assigned",
                f"You were assigned {key}.",
                issue_id,
            )
        )
    elif event_type == "issue.comment.created":
        recipients = {payload.get("reporter_id"), payload.get("assignee_id")} - {
            None,
            actor_id,
        }
        for recipient_id in recipients:
            result.append(
                (
                    recipient_id,
                    "issue_comment",
                    "New issue comment",
                    f"A comment was added to {key}.",
                    issue_id,
                )
            )
        for recipient_id in set(payload.get("new_mentioned_user_ids", [])) - {actor_id}:
            result.append(
                (
                    recipient_id,
                    "mention",
                    "You were mentioned",
                    f"You were mentioned in a comment on {key}.",
                    issue_id,
                )
            )
    elif event_type in ("sprint.started", "sprint.completed"):
        title = (
            "Sprint started" if event_type.endswith("started") else "Sprint completed"
        )
        for recipient_id in set(payload.get("recipient_ids", [])) - {actor_id}:
            result.append(
                (
                    recipient_id,
                    event_type.replace(".", "_"),
                    title,
                    payload.get("message", title),
                    payload.get("sprint_id"),
                )
            )

    seen = set()
    notifications = []
    for recipient_id, kind, title, message, related_id in result:
        if not recipient_id or (recipient_id, kind) in seen:
            continue
        seen.add((recipient_id, kind))
        notifications.append(
            {
                "workspace_id": uuid.UUID(str(workspace_id)),
                "recipient_id": uuid.UUID(str(recipient_id)),
                "actor_id": uuid.UUID(str(actor_id)) if actor_id else None,
                "notification_type": kind,
                "title": title,
                "message": message[:500],
                "related_resource_id": (
                    uuid.UUID(str(related_id)) if related_id else None
                ),
                "event_id": event_id,
            }
        )
    return notifications


def process_event(event_id, event_type, payload):
    with transaction.atomic():
        event, _ = NotificationEvent.objects.get_or_create(
            event_id=event_id,
            defaults={"event_type": event_type, "payload": payload},
        )
        event = NotificationEvent.objects.select_for_update().get(pk=event_id)
        if event.status in (
            NotificationEvent.Status.PROCESSED,
            NotificationEvent.Status.FAILED,
        ):
            return True
        if event.next_attempt_at > timezone.now():
            return False
        try:
            rows = event_notifications(event.event_id, event.event_type, event.payload)
            for row in rows:
                Notification.objects.get_or_create(
                    event_id=event.event_id,
                    recipient_id=row["recipient_id"],
                    notification_type=row["notification_type"],
                    defaults=row,
                )
        except (ValueError, TypeError, KeyError) as exc:
            event.attempts += 1
            event.last_error = type(exc).__name__[:200]
            if event.attempts >= 5:
                event.status = NotificationEvent.Status.FAILED
            else:
                event.next_attempt_at = timezone.now() + timedelta(
                    seconds=min(2**event.attempts, 60)
                )
            event.save(
                update_fields=["attempts", "last_error", "status", "next_attempt_at"]
            )
            return event.status == NotificationEvent.Status.FAILED
        event.status = NotificationEvent.Status.PROCESSED
        event.processed_at = timezone.now()
        event.last_error = ""
        event.save(update_fields=["status", "processed_at", "last_error"])
        return True


@shared_task(ignore_result=True, max_retries=5)
def consume_issue_events():
    client = redis.Redis.from_url(
        settings.ISSUE_EVENTS_REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=3,
        socket_timeout=3,
    )
    stream = settings.ISSUE_EVENTS_STREAM
    cursor, _ = NotificationCursor.objects.get_or_create(name=stream)
    try:
        entries = client.xread({stream: cursor.last_stream_id}, count=100, block=1000)
        processed = 0
        for _, messages in entries:
            for message_id, fields in messages:
                try:
                    payload = json.loads(fields.get("payload", "{}"))
                    event_id = fields["event_id"]
                    event_type = fields["event_type"]
                    if not isinstance(payload, dict):
                        raise ValueError("Invalid event payload")
                except (ValueError, KeyError, TypeError):
                    # Malformed records are consumed so one bad message cannot block the stream.
                    with transaction.atomic():
                        cursor = NotificationCursor.objects.select_for_update().get(
                            pk=stream
                        )
                        cursor.last_stream_id = message_id
                        cursor.save(update_fields=["last_stream_id", "updated_at"])
                    continue
                if not process_event(event_id, event_type, payload):
                    return processed
                with transaction.atomic():
                    cursor = NotificationCursor.objects.select_for_update().get(
                        pk=stream
                    )
                    if tuple(map(int, message_id.split("-"))) > tuple(
                        map(int, cursor.last_stream_id.split("-"))
                    ):
                        cursor.last_stream_id = message_id
                        cursor.save(update_fields=["last_stream_id", "updated_at"])
                processed += 1
        return processed
    finally:
        client.close()
