import uuid
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient

from notifications.models import Notification, NotificationEvent
from notifications.tasks import process_event


class NotificationEventTests(TestCase):
    def test_replayed_event_does_not_duplicate_notifications(self):
        workspace_id = uuid.uuid4()
        actor_id = uuid.uuid4()
        recipient_id = uuid.uuid4()
        issue_id = uuid.uuid4()
        event_id = str(uuid.uuid4())
        payload = {
            "workspace_id": str(workspace_id),
            "actor_id": str(actor_id),
            "reporter_id": str(recipient_id),
            "assignee_id": None,
            "issue_id": str(issue_id),
            "issue_key": "TEM-1",
            "new_mentioned_user_ids": [str(recipient_id)],
        }

        self.assertTrue(process_event(event_id, "issue.comment.created", payload))
        self.assertTrue(process_event(event_id, "issue.comment.created", payload))

        self.assertEqual(Notification.objects.filter(event_id=event_id).count(), 2)
        self.assertEqual(NotificationEvent.objects.get(pk=event_id).status, NotificationEvent.Status.PROCESSED)


class NotificationAPITests(TestCase):
    def setUp(self):
        self.workspace_id = uuid.uuid4()
        self.actor_id = uuid.uuid4()
        self.other_user_id = uuid.uuid4()
        self.client = APIClient()
        self.client.force_authenticate(
            user=SimpleNamespace(id=self.actor_id, is_authenticated=True),
            token="test-session",
        )
        patcher = patch("notifications.views.require_workspace_access", return_value="member")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_list_is_scoped_to_current_user(self):
        own = Notification.objects.create(
            workspace_id=self.workspace_id,
            recipient_id=self.actor_id,
            notification_type="issue_assigned",
            title="Assigned",
            message="You were assigned an issue.",
            event_id=str(uuid.uuid4()),
        )
        Notification.objects.create(
            workspace_id=self.workspace_id,
            recipient_id=self.other_user_id,
            notification_type="issue_assigned",
            title="Other",
            message="Private notification.",
            event_id=str(uuid.uuid4()),
        )
        response = self.client.get(f"/api/workspaces/{self.workspace_id}/notifications/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["id"] for item in response.data["results"]], [str(own.id)])

    def test_user_cannot_mark_another_users_notification_read(self):
        other = Notification.objects.create(
            workspace_id=self.workspace_id,
            recipient_id=self.other_user_id,
            notification_type="issue_assigned",
            title="Private",
            message="Private notification.",
            event_id=str(uuid.uuid4()),
        )
        response = self.client.patch(
            f"/api/workspaces/{self.workspace_id}/notifications/{other.id}/read/",
            {},
            format="json",
        )
        self.assertEqual(response.status_code, 404)
