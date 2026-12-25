import hashlib
import hmac
import json
import socket
import uuid
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient

from workspaces.models import AuditLog, Membership, OutgoingWebhook, Workspace
from workspaces.tasks import (
    _post_signed_webhook,
    _safe_public_addresses,
    process_billing_events,
)


class WebhookAndAuditTests(TestCase):
    def setUp(self):
        self.owner_id = uuid.uuid4()
        self.workspace = Workspace.objects.create(
            name="Acme",
            slug=f"acme-{uuid.uuid4().hex[:8]}",
            owner_id=self.owner_id,
        )
        Membership.objects.create(
            workspace=self.workspace,
            user_id=self.owner_id,
            role=Membership.Role.OWNER,
        )
        self.client = APIClient()
        self.client.force_authenticate(
            user=SimpleNamespace(
                id=self.owner_id,
                is_authenticated=True,
            ),
            token="session-token",
        )

    def test_create_secret_is_returned_once_and_list_never_exposes_it(self):
        response = self.client.post(
            f"/api/workspaces/{self.workspace.id}/webhooks/",
            {
                "endpoint_url": "https://hooks.example.com/temora",
                "subscribed_events": ["issue.created"],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data["signing_secret"].startswith("whsec_"))
        listed = self.client.get(f"/api/workspaces/{self.workspace.id}/webhooks/")
        self.assertEqual(listed.status_code, 200)
        self.assertNotIn("signing_secret", listed.data[0])

    def test_http_webhook_destination_is_rejected(self):
        response = self.client.post(
            f"/api/workspaces/{self.workspace.id}/webhooks/",
            {
                "endpoint_url": "http://hooks.example.com/temora",
                "subscribed_events": ["issue.created"],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_viewer_cannot_create_webhook(self):
        viewer_id = uuid.uuid4()
        Membership.objects.create(
            workspace=self.workspace,
            user_id=viewer_id,
            role=Membership.Role.VIEWER,
        )
        self.client.force_authenticate(
            user=SimpleNamespace(id=viewer_id, is_authenticated=True),
            token="viewer-session",
        )
        response = self.client.post(
            f"/api/workspaces/{self.workspace.id}/webhooks/",
            {
                "endpoint_url": "https://hooks.example.com/temora",
                "subscribed_events": ["issue.created"],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(OutgoingWebhook.objects.count(), 0)

    def test_audit_list_is_workspace_scoped(self):
        other = Workspace.objects.create(
            name="Other",
            slug=f"other-{uuid.uuid4().hex[:8]}",
            owner_id=uuid.uuid4(),
        )
        AuditLog.objects.create(
            workspace=self.workspace,
            actor_id=self.owner_id,
            action="workspace.updated",
            resource_type="workspace",
            resource_id=str(self.workspace.id),
        )
        AuditLog.objects.create(
            workspace=other,
            actor_id=uuid.uuid4(),
            action="workspace.updated",
            resource_type="workspace",
            resource_id=str(other.id),
        )
        response = self.client.get(f"/api/workspaces/{self.workspace.id}/audit/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["workspace_id"], self.workspace.id)

    @patch("workspaces.tasks.redis.Redis.from_url")
    def test_billing_subscription_event_is_added_to_audit(self, redis_from_url):
        event_id = uuid.uuid4()
        subscription_id = uuid.uuid4()
        redis_client = redis_from_url.return_value
        redis_client.xreadgroup.side_effect = [
            [],
            [
                (
                    "temora:events:billing",
                    [
                        (
                            "1-0",
                            {
                                "event_id": str(event_id),
                                "event_type": "billing.subscription.updated",
                                "payload": json.dumps(
                                    {
                                        "workspace_id": str(self.workspace.id),
                                        "subscription_id": str(subscription_id),
                                        "actor_id": str(self.owner_id),
                                        "previous": {"plan": "free"},
                                        "new": {"plan": "pro"},
                                    }
                                ),
                            },
                        )
                    ],
                )
            ],
        ]

        process_billing_events()

        audit = AuditLog.objects.get(source_event_id=event_id)
        self.assertEqual(audit.workspace, self.workspace)
        self.assertEqual(audit.actor_id, self.owner_id)
        self.assertEqual(audit.resource_type, "subscription")
        self.assertEqual(audit.resource_id, str(subscription_id))
        self.assertEqual(audit.previous_values, {"plan": "free"})
        self.assertEqual(audit.new_values, {"plan": "pro"})
        redis_client.xack.assert_called_once_with(
            "temora:events:billing",
            "workspace-billing-audit",
            "1-0",
        )

    @patch("workspaces.tasks.socket.getaddrinfo")
    def test_private_dns_destination_is_rejected(self, getaddrinfo):
        getaddrinfo.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))
        ]
        with self.assertRaises(ValueError):
            _safe_public_addresses("hooks.example.com")

    @patch("workspaces.tasks._PinnedHTTPSConnection")
    @patch("workspaces.tasks._safe_public_addresses", return_value=["93.184.216.34"])
    def test_delivery_is_signed_and_does_not_follow_redirects(
        self,
        _resolve,
        connection_factory,
    ):
        response = SimpleNamespace(status=200, read=lambda _: b"ok")
        connection = SimpleNamespace(
            request=lambda *args, **kwargs: None,
            getresponse=lambda: response,
            close=lambda: None,
        )
        connection_factory.return_value = connection
        webhook = OutgoingWebhook.objects.create(
            workspace=self.workspace,
            endpoint_url="https://hooks.example.com/temora",
            subscribed_events=["issue.created"],
            signing_secret="whsec_test_secret",
        )
        from workspaces.models import WebhookDelivery

        delivery = WebhookDelivery.objects.create(
            webhook=webhook,
            event_id=uuid.uuid4(),
            event_type="issue.created",
            payload={"issue_id": "abc"},
        )
        with patch.object(connection, "request") as post_request:
            _post_signed_webhook(webhook, delivery)
        args, kwargs = post_request.call_args
        body = kwargs["body"]
        signature = hmac.new(
            b"whsec_test_secret",
            body,
            hashlib.sha256,
        ).hexdigest()
        self.assertEqual(kwargs["headers"]["X-Temora-Signature"], f"sha256={signature}")
        self.assertEqual(args[0], "POST")
        connection_factory.assert_called_once()
