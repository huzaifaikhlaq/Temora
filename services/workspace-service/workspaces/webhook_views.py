import secrets
import uuid

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .audit import record_audit
from .models import AuditLog, Membership, OutgoingWebhook, WebhookDelivery
from .permissions import MANAGERS, get_membership, require_role
from .webhook_serializers import (
    AuditLogSerializer,
    OutgoingWebhookSerializer,
    WebhookDeliverySerializer,
)


class AuditPagination(LimitOffsetPagination):
    default_limit = 50
    max_limit = 100


class WorkspaceAuditLogs(APIView):
    permission_classes = [IsAuthenticated]
    pagination_class = AuditPagination

    def get(self, request, workspace_id):
        get_membership(request.user, workspace_id)
        logs = AuditLog.objects.filter(workspace_id=workspace_id)
        project_id = request.query_params.get("project_id")
        action = request.query_params.get("action")
        resource_type = request.query_params.get("resource_type")
        if project_id:
            try:
                project_id = uuid.UUID(project_id)
            except ValueError as error:
                raise ValidationError({"project_id": "Must be a valid project UUID."}) from error
            logs = logs.filter(project_id=project_id)
        if action:
            if len(action) > 100:
                raise ValidationError({"action": "Must be at most 100 characters."})
            logs = logs.filter(action=action)
        if resource_type:
            if len(resource_type) > 60:
                raise ValidationError({"resource_type": "Must be at most 60 characters."})
            logs = logs.filter(resource_type=resource_type)
        pager = self.pagination_class()
        page = pager.paginate_queryset(logs, request, view=self)
        return pager.get_paginated_response(AuditLogSerializer(page, many=True).data)


class OutgoingWebhookCollection(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        get_membership(request.user, workspace_id)
        webhooks = OutgoingWebhook.objects.filter(workspace_id=workspace_id)
        return Response(OutgoingWebhookSerializer(webhooks, many=True).data)

    def post(self, request, workspace_id):
        membership = require_role(request.user, workspace_id, MANAGERS)
        serializer = OutgoingWebhookSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        signing_secret = "whsec_" + secrets.token_urlsafe(32)
        with transaction.atomic():
            webhook = serializer.save(
                workspace=membership.workspace,
                signing_secret=signing_secret,
            )
            record_audit(
                workspace=membership.workspace,
                actor_id=request.user.id,
                action="webhook.created",
                resource_type="webhook",
                resource_id=webhook.id,
                new_values={
                    "endpoint_url": webhook.endpoint_url,
                    "subscribed_events": webhook.subscribed_events,
                    "enabled": webhook.enabled,
                },
            )
        return Response(
            {
                **OutgoingWebhookSerializer(webhook).data,
                "signing_secret": signing_secret,
            },
            status=status.HTTP_201_CREATED,
        )


class OutgoingWebhookDetail(APIView):
    permission_classes = [IsAuthenticated]

    def get_webhook(self, request, workspace_id, webhook_id, write=False):
        if write:
            require_role(request.user, workspace_id, MANAGERS)
        else:
            get_membership(request.user, workspace_id)
        return get_object_or_404(
            OutgoingWebhook,
            workspace_id=workspace_id,
            pk=webhook_id,
        )

    def patch(self, request, workspace_id, webhook_id):
        webhook = self.get_webhook(request, workspace_id, webhook_id, write=True)
        serializer = OutgoingWebhookSerializer(
            webhook,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        previous = {
            "endpoint_url": webhook.endpoint_url,
            "subscribed_events": webhook.subscribed_events,
            "enabled": webhook.enabled,
        }
        with transaction.atomic():
            webhook = serializer.save()
            record_audit(
                workspace=webhook.workspace,
                actor_id=request.user.id,
                action="webhook.updated",
                resource_type="webhook",
                resource_id=webhook.id,
                previous_values=previous,
                new_values={
                    "endpoint_url": webhook.endpoint_url,
                    "subscribed_events": webhook.subscribed_events,
                    "enabled": webhook.enabled,
                },
            )
        return Response(OutgoingWebhookSerializer(webhook).data)

    def delete(self, request, workspace_id, webhook_id):
        webhook = self.get_webhook(request, workspace_id, webhook_id, write=True)
        with transaction.atomic():
            record_audit(
                workspace=webhook.workspace,
                actor_id=request.user.id,
                action="webhook.deleted",
                resource_type="webhook",
                resource_id=webhook.id,
                previous_values={
                    "endpoint_url": webhook.endpoint_url,
                    "subscribed_events": webhook.subscribed_events,
                    "enabled": webhook.enabled,
                },
            )
            webhook.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class OutgoingWebhookDeliveries(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, webhook_id):
        get_membership(request.user, workspace_id)
        get_object_or_404(
            OutgoingWebhook,
            workspace_id=workspace_id,
            pk=webhook_id,
        )
        deliveries = WebhookDelivery.objects.filter(
            webhook_id=webhook_id,
            webhook__workspace_id=workspace_id,
        )
        pager = AuditPagination()
        page = pager.paginate_queryset(deliveries, request, view=self)
        return pager.get_paginated_response(
            WebhookDeliverySerializer(page, many=True).data
        )
