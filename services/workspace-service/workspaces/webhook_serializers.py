from urllib.parse import urlsplit

from rest_framework import serializers

from .models import OutgoingWebhook, WebhookDelivery, AuditLog


SUPPORTED_WEBHOOK_EVENTS = {
    "issue.created",
    "issue.updated",
    "issue.assigned",
    "issue.status_changed",
    "comment.created",
    "issue.comment.created",
    "sprint.started",
    "sprint.completed",
}


class OutgoingWebhookSerializer(serializers.ModelSerializer):
    delivery_summary = serializers.SerializerMethodField()

    class Meta:
        model = OutgoingWebhook
        fields = [
            "id",
            "endpoint_url",
            "subscribed_events",
            "enabled",
            "created_at",
            "updated_at",
            "delivery_summary",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "delivery_summary"]

    def validate_endpoint_url(self, value):
        parsed = urlsplit(value)
        try:
            port = parsed.port
        except ValueError as error:
            raise serializers.ValidationError("Webhook URL contains an invalid port.") from error
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.fragment
            or port not in (None, 443)
        ):
            raise serializers.ValidationError(
                "Webhook destinations must use HTTPS on port 443 without credentials or fragments."
            )
        return value

    def validate_subscribed_events(self, value):
        if not isinstance(value, list) or not value or len(value) > len(SUPPORTED_WEBHOOK_EVENTS):
            raise serializers.ValidationError("Choose at least one supported event.")
        if any(not isinstance(event, str) or event not in SUPPORTED_WEBHOOK_EVENTS for event in value):
            raise serializers.ValidationError("One or more webhook events are unsupported.")
        return list(dict.fromkeys(value))

    def get_delivery_summary(self, webhook):
        latest = webhook.deliveries.order_by("-created_at").first()
        if latest is None:
            return None
        return {
            "status": latest.status,
            "response_status": latest.response_status,
            "created_at": latest.created_at,
        }


class WebhookDeliverySerializer(serializers.ModelSerializer):
    class Meta:
        model = WebhookDelivery
        fields = [
            "id",
            "event_id",
            "event_type",
            "status",
            "attempts",
            "response_status",
            "last_error",
            "created_at",
            "delivered_at",
        ]
        read_only_fields = fields


class AuditLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLog
        fields = [
            "id",
            "workspace_id",
            "project_id",
            "actor_id",
            "action",
            "resource_type",
            "resource_id",
            "previous_values",
            "new_values",
            "created_at",
        ]
        read_only_fields = fields
