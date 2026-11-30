import logging
import hashlib
import hmac
import http.client
import ipaddress
import json
import socket
import ssl
from datetime import timedelta
from urllib.parse import urlsplit
import uuid

import redis
from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import AuditLog, Invitation, OutgoingWebhook, WebhookDelivery, Workspace
from .webhook_serializers import SUPPORTED_WEBHOOK_EVENTS


logger = logging.getLogger(__name__)

WEBHOOK_MAX_ATTEMPTS = 5
AUDIT_EVENT_TYPES = {
    "issue.created",
    "issue.updated",
    "issue.assigned",
    "issue.status_changed",
    "issue.comment.created",
    "issue.comment.updated",
    "issue.comment.deleted",
    "issue.attachment.created",
    "issue.attachment.deleted",
    "sprint.started",
    "sprint.completed",
}


def _safe_public_addresses(hostname):
    if hostname.lower().rstrip(".") in {"localhost", "localhost.localdomain"}:
        raise ValueError("Local webhook destinations are blocked.")
    records = socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)
    addresses = list(dict.fromkeys(record[4][0] for record in records))
    if not addresses:
        raise ValueError("Webhook destination did not resolve.")
    for address in addresses:
        if not ipaddress.ip_address(address.split("%", 1)[0]).is_global:
            raise ValueError("Webhook destinations must resolve only to public IP addresses.")
    return addresses


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Connect to a validated IP while keeping the original host for TLS SNI."""

    def __init__(self, host, address, **kwargs):
        super().__init__(host, **kwargs)
        self._pinned_address = address

    def connect(self):
        raw_socket = socket.create_connection(
            (self._pinned_address, self.port),
            self.timeout,
            self.source_address,
        )
        self.sock = self._context.wrap_socket(
            raw_socket,
            server_hostname=self.host,
        )


def _post_signed_webhook(webhook, delivery):
    parsed = urlsplit(webhook.endpoint_url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.port not in (None, 443):
        raise ValueError("Webhook URL is not an allowed HTTPS destination.")
    addresses = _safe_public_addresses(parsed.hostname)
    body = json.dumps(
        {
            "id": str(delivery.event_id),
            "type": delivery.event_type,
            "created_at": delivery.created_at.isoformat(),
            "data": delivery.payload,
        },
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    signature = hmac.new(
        webhook.signing_secret.encode("utf-8"),
        body,
        hashlib.sha256,
    ).hexdigest()
    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query
    connection = _PinnedHTTPSConnection(
        parsed.hostname,
        addresses[0],
        timeout=8,
        context=ssl.create_default_context(),
    )
    try:
        connection.request(
            "POST",
            path,
            body=body,
            headers={
                "Host": parsed.netloc,
                "Content-Type": "application/json",
                "Content-Length": str(len(body)),
                "X-Temora-Event": delivery.event_type,
                "X-Temora-Delivery": str(delivery.id),
                "X-Temora-Signature": f"sha256={signature}",
                "User-Agent": "Temora-Webhooks/1.0",
            },
        )
        response = connection.getresponse()
        response.read(1024)
        if response.status < 200 or response.status >= 300:
            raise RuntimeError(f"Webhook returned HTTP {response.status}.")
        return response.status
    finally:
        connection.close()


@shared_task(name="workspaces.process_issue_events")
def process_issue_events():
    """Persist audit rows and webhook deliveries before acknowledging stream items."""
    client = redis.Redis.from_url(settings.ISSUE_EVENTS_REDIS_URL, decode_responses=True)
    try:
        try:
            client.xgroup_create(
                settings.ISSUE_EVENTS_STREAM,
                settings.WEBHOOK_CONSUMER_GROUP,
                id="0",
                mkstream=True,
            )
        except redis.ResponseError as error:
            if "BUSYGROUP" not in str(error):
                raise
        consumer = settings.WEBHOOK_CONSUMER_NAME
        pending = client.xreadgroup(
            settings.WEBHOOK_CONSUMER_GROUP,
            consumer,
            {settings.ISSUE_EVENTS_STREAM: "0"},
            count=50,
        )
        fresh = client.xreadgroup(
            settings.WEBHOOK_CONSUMER_GROUP,
            consumer,
            {settings.ISSUE_EVENTS_STREAM: ">"},
            count=50,
            block=1,
        )
        for stream_name, entries in pending + fresh:
            for stream_id, fields in entries:
                try:
                    event_id = uuid.UUID(fields["event_id"])
                    event_type = fields["event_type"]
                    payload = json.loads(fields["payload"])
                    workspace_id = uuid.UUID(payload["workspace_id"])
                    workspace = Workspace.objects.filter(pk=workspace_id).first()
                    if event_type not in AUDIT_EVENT_TYPES or workspace is None:
                        client.xack(stream_name, settings.WEBHOOK_CONSUMER_GROUP, stream_id)
                        continue
                    actor = payload.get("actor_id") or payload.get("author_id")
                    if not actor:
                        actor = uuid.UUID(int=0)
                    project_id = payload.get("project_id")
                    with transaction.atomic():
                        AuditLog.objects.get_or_create(
                            source_event_id=event_id,
                            defaults={
                                "workspace": workspace,
                                "project_id": project_id,
                                "actor_id": actor,
                                "action": event_type,
                                "resource_type": (
                                    "sprint"
                                    if event_type.startswith("sprint.")
                                    else
                                    "comment"
                                    if ".comment." in event_type
                                    else "attachment"
                                    if ".attachment." in event_type
                                    else "issue"
                                ),
                                "resource_id": (
                                    payload.get("comment_id")
                                    if ".comment." in event_type
                                    else payload.get("attachment_id")
                                    if ".attachment." in event_type
                                    else payload.get("sprint_id")
                                    if event_type.startswith("sprint.")
                                    else payload.get("issue_id")
                                ) or str(event_id),
                                "previous_values": payload.get("previous", {}),
                                "new_values": {
                                    key: payload[key]
                                    for key in ("status", "assignee_id", "issue_key", "comment_id", "sprint_id", "message")
                                    if key in payload
                                },
                            },
                        )
                        normalized_type = (
                            "comment.created"
                            if event_type == "issue.comment.created"
                            else event_type
                        )
                        if normalized_type not in SUPPORTED_WEBHOOK_EVENTS:
                            client.xack(stream_name, settings.WEBHOOK_CONSUMER_GROUP, stream_id)
                            continue
                        for webhook in OutgoingWebhook.objects.filter(
                            workspace=workspace,
                            enabled=True,
                        ):
                            if event_type not in webhook.subscribed_events and normalized_type not in webhook.subscribed_events:
                                continue
                            delivery, created = WebhookDelivery.objects.get_or_create(
                                webhook=webhook,
                                event_id=event_id,
                                defaults={
                                    "event_type": normalized_type,
                                    "payload": payload,
                                },
                            )
                            if created:
                                transaction.on_commit(
                                    lambda delivery_id=str(delivery.id): deliver_webhook.delay(delivery_id)
                                )
                    client.xack(stream_name, settings.WEBHOOK_CONSUMER_GROUP, stream_id)
                except Exception:
                    logger.exception("Issue event processing failed; leaving the event pending.")
                    raise
    finally:
        client.close()


@shared_task(name="workspaces.deliver_webhook")
def deliver_webhook(delivery_id):
    now = timezone.now()
    with transaction.atomic():
        delivery = (
            WebhookDelivery.objects.select_for_update()
            .select_related("webhook")
            .get(pk=delivery_id)
        )
        if delivery.status == WebhookDelivery.Status.DELIVERED:
            return
        if delivery.next_attempt_at and delivery.next_attempt_at > now:
            return
        if delivery.attempts >= WEBHOOK_MAX_ATTEMPTS:
            delivery.status = WebhookDelivery.Status.FAILED
            delivery.save(update_fields=["status", "updated_at"])
            return
        delivery.status = WebhookDelivery.Status.DELIVERING
        delivery.attempts += 1
        delivery.save(update_fields=["status", "attempts", "updated_at"])

    try:
        response_status = _post_signed_webhook(delivery.webhook, delivery)
    except Exception as error:
        delivery.refresh_from_db()
        delivery.last_error = (
            str(error)[:200]
            if isinstance(error, (ValueError, RuntimeError))
            else f"Delivery failed: {type(error).__name__}."
        )
        if delivery.attempts >= WEBHOOK_MAX_ATTEMPTS:
            delivery.status = WebhookDelivery.Status.FAILED
            delivery.next_attempt_at = None
        else:
            delay = min(30 * (2 ** (delivery.attempts - 1)), 1800)
            delivery.status = WebhookDelivery.Status.PENDING
            delivery.next_attempt_at = timezone.now() + timedelta(seconds=delay)
        delivery.save(
            update_fields=["status", "next_attempt_at", "last_error", "updated_at"]
        )
        if delivery.status == WebhookDelivery.Status.PENDING:
            deliver_webhook.apply_async(
                args=[str(delivery.id)],
                countdown=delay,
            )
        logger.warning("Webhook delivery %s failed: %s", delivery.id, delivery.last_error)
        return

    delivery.status = WebhookDelivery.Status.DELIVERED
    delivery.response_status = response_status
    delivery.last_error = ""
    delivery.next_attempt_at = None
    delivery.delivered_at = timezone.now()
    delivery.save(
        update_fields=[
            "status",
            "response_status",
            "last_error",
            "next_attempt_at",
            "delivered_at",
            "updated_at",
        ]
    )


@shared_task(name="workspaces.recover_webhook_deliveries")
def recover_webhook_deliveries():
    now = timezone.now()
    stale = now - timedelta(minutes=5)
    ids = list(
        WebhookDelivery.objects.filter(
            Q(status=WebhookDelivery.Status.PENDING, next_attempt_at__lte=now)
            | Q(status=WebhookDelivery.Status.PENDING, next_attempt_at__isnull=True)
            | Q(status=WebhookDelivery.Status.DELIVERING, updated_at__lt=stale),
        ).values_list("id", flat=True)[:100]
    )
    for delivery_id in ids:
        deliver_webhook.delay(str(delivery_id))


@shared_task(name="workspaces.process_project_events")
def process_project_events():
    client = redis.Redis.from_url(
        settings.ISSUE_EVENTS_REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=3,
        socket_timeout=3,
    )
    stream = settings.PROJECT_EVENTS_STREAM
    group = settings.PROJECT_AUDIT_CONSUMER_GROUP
    consumer = settings.PROJECT_AUDIT_CONSUMER_NAME
    try:
        try:
            client.xgroup_create(stream, group, id="0", mkstream=True)
        except redis.ResponseError as error:
            if "BUSYGROUP" not in str(error):
                raise
        pending = client.xreadgroup(group, consumer, {stream: "0"}, count=50)
        fresh = client.xreadgroup(group, consumer, {stream: ">"}, count=50, block=1)
        for stream_name, entries in pending + fresh:
            for stream_id, fields in entries:
                try:
                    event_id = uuid.UUID(fields["event_id"])
                    payload = json.loads(fields["payload"])
                    workspace_id = uuid.UUID(payload["workspace_id"])
                    project_id = uuid.UUID(payload["project_id"])
                    actor_id = uuid.UUID(payload["actor_id"])
                    if fields["event_type"] not in {"project.created", "project.updated"}:
                        client.xack(stream_name, group, stream_id)
                        continue
                    workspace = Workspace.objects.filter(pk=workspace_id).first()
                    if workspace is None:
                        client.xack(stream_name, group, stream_id)
                        continue
                    AuditLog.objects.get_or_create(
                        source_event_id=event_id,
                        defaults={
                            "workspace": workspace,
                            "project_id": project_id,
                            "actor_id": actor_id,
                            "action": fields["event_type"],
                            "resource_type": "project",
                            "resource_id": str(project_id),
                            "previous_values": payload.get("previous", {}),
                            "new_values": payload.get("new", {}),
                        },
                    )
                    client.xack(stream_name, group, stream_id)
                except (ValueError, KeyError, TypeError):
                    logger.exception("Malformed project event was discarded.")
                    client.xack(stream_name, group, stream_id)
                except Exception:
                    logger.exception("Project audit event processing failed; leaving it pending.")
                    raise
    finally:
        client.close()


@shared_task(name="workspaces.process_billing_events")
def process_billing_events():
    client = redis.Redis.from_url(
        settings.BILLING_EVENTS_REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=3,
        socket_timeout=3,
    )
    stream = settings.BILLING_EVENTS_STREAM
    group = settings.BILLING_AUDIT_CONSUMER_GROUP
    consumer = settings.BILLING_AUDIT_CONSUMER_NAME
    try:
        try:
            client.xgroup_create(stream, group, id="0", mkstream=True)
        except redis.ResponseError as error:
            if "BUSYGROUP" not in str(error):
                raise
        pending = client.xreadgroup(group, consumer, {stream: "0"}, count=50)
        fresh = client.xreadgroup(group, consumer, {stream: ">"}, count=50, block=1)
        for stream_name, entries in pending + fresh:
            for stream_id, fields in entries:
                try:
                    event_id = uuid.UUID(fields["event_id"])
                    payload = json.loads(fields["payload"])
                    workspace_id = uuid.UUID(payload["workspace_id"])
                    subscription_id = uuid.UUID(payload["subscription_id"])
                    if fields["event_type"] != "billing.subscription.updated":
                        client.xack(stream_name, group, stream_id)
                        continue
                    workspace = Workspace.objects.filter(pk=workspace_id).first()
                    if workspace is None:
                        client.xack(stream_name, group, stream_id)
                        continue
                    actor_id = payload.get("actor_id")
                    AuditLog.objects.get_or_create(
                        source_event_id=event_id,
                        defaults={
                            "workspace": workspace,
                            "actor_id": uuid.UUID(actor_id) if actor_id else uuid.UUID(int=0),
                            "action": fields["event_type"],
                            "resource_type": "subscription",
                            "resource_id": str(subscription_id),
                            "previous_values": payload.get("previous", {}),
                            "new_values": payload.get("new", {}),
                        },
                    )
                    client.xack(stream_name, group, stream_id)
                except (ValueError, KeyError, TypeError):
                    logger.exception("Malformed billing event was discarded.")
                    client.xack(stream_name, group, stream_id)
                except Exception:
                    logger.exception("Billing audit event processing failed; leaving it pending.")
                    raise
    finally:
        client.close()


@shared_task(bind=True, max_retries=5)
def deliver_invitation_email(self, invitation_id, raw_token):
    invitation = Invitation.objects.select_related("workspace").get(
        pk=invitation_id
    )
    if invitation.status != Invitation.Status.PENDING:
        logger.info("Skipping email for non-pending invitation %s", invitation_id)
        return

    invitation.email_attempts += 1
    invitation.save(update_fields=["email_attempts"])

    url = (
        f"{settings.FRONTEND_URL}/invitations/accept"
        f"?token={raw_token}"
    )
    try:
        send_mail(
            subject=f"Join {invitation.workspace.name} on Temora",
            message=(
                f"You have been invited to join "
                f"{invitation.workspace.name}.\n\n"
                f"Accept your invitation:\n{url}\n\n"
                "If you did not expect this invitation, "
                "you can ignore this email."
            ),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[invitation.email],
            fail_silently=False,
        )
    except Exception as error:
        invitation.email_last_error = str(error)[:4000]
        if self.request.retries >= self.max_retries:
            invitation.email_status = "failed"
            invitation.save(update_fields=["email_status", "email_last_error"])
            logger.exception("Invitation email delivery failed permanently: %s", invitation_id)
            raise

        invitation.save(update_fields=["email_last_error"])
        logger.warning(
            "Invitation email delivery failed; retry %s/%s: %s",
            self.request.retries + 1,
            self.max_retries,
            invitation_id,
            exc_info=True,
        )
        raise self.retry(exc=error, countdown=min(60 * (2 ** self.request.retries), 3600))

    invitation.email_status = "sent"
    invitation.email_sent_at = timezone.now()
    invitation.email_last_error = ""
    invitation.save(
        update_fields=["email_status", "email_sent_at", "email_last_error"]
    )
    logger.info("Invitation email delivered: %s", invitation_id)
