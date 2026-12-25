import uuid
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.test import APIClient

from issues.models import Issue
from issues.permissions import validate_assignee
from issues.sprint_guard import validate_sprint_assignment


class IssueAPITests(TestCase):
    def setUp(self):
        self.workspace_id = uuid.uuid4()
        self.project_id = uuid.uuid4()
        self.user_id = uuid.uuid4()
        self.client = APIClient()
        self.client.force_authenticate(
            user=SimpleNamespace(id=self.user_id, is_authenticated=True),
            token="test-session",
        )
        patcher = patch("issues.views.require_scope", side_effect=self.check_scope)
        patcher.start()
        self.addCleanup(patcher.stop)
        billing_patcher = patch("issues.services.enforce_limit")
        billing_patcher.start()
        self.addCleanup(billing_patcher.stop)
        self.list_url = f"/api/workspaces/{self.workspace_id}/projects/{self.project_id}/issues/"

    def check_scope(self, request, workspace_id, project_id, write=False, include_role=False):
        if workspace_id != self.workspace_id or project_id != self.project_id:
            raise NotFound("Project not found.")
        project = {
            "id": str(project_id),
            "workspace_id": str(workspace_id),
            "key": "TEM",
            "archived_at": None,
        }
        return (project, "member") if include_role else project

    def test_member_can_create_and_read_issue(self):
        response = self.client.post(
            self.list_url,
            {"title": "Add issue tracking"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data["key"].startswith("TEM-"))
        self.assertEqual(response.data["workspace_id"], str(self.workspace_id))
        self.assertEqual(response.data["project_id"], str(self.project_id))
        detail = self.client.get(f"{self.list_url}{response.data['id']}/")
        self.assertEqual(detail.status_code, 200)

    def test_issue_list_is_scoped_to_project(self):
        own = Issue.objects.create(
            workspace_id=self.workspace_id,
            project_id=self.project_id,
            reporter_id=self.user_id,
            number=1,
            key="TEM-1",
            title="Selected",
        )
        Issue.objects.create(
            workspace_id=self.workspace_id,
            project_id=uuid.uuid4(),
            reporter_id=self.user_id,
            number=1,
            key="OTH-1",
            title="Other",
        )
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["id"] for item in response.data], [str(own.id)])

    def test_invalid_priority_is_rejected(self):
        response = self.client.post(
            self.list_url,
            {"title": "Bad priority", "priority": "blocker"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_health_endpoint(self):
        response = APIClient().get("/api/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"status": "ok"})

    def test_viewer_cannot_create_issue(self):
        with patch(
            "issues.views.require_scope",
            side_effect=PermissionDenied("Viewers cannot modify issues"),
        ):
            response = self.client.post(
                self.list_url,
                {"title": "Blocked write"},
                format="json",
            )
        self.assertEqual(response.status_code, 403)

    def test_draft_issue_hidden_from_other_members(self):
        draft = Issue.objects.create(
            workspace_id=self.workspace_id,
            project_id=self.project_id,
            reporter_id=uuid.uuid4(),
            number=2,
            key="TEM-2",
            title="Private draft",
            is_draft=True,
        )
        list_response = self.client.get(f"{self.list_url}?include_drafts=1")
        self.assertEqual(list_response.status_code, 200)
        self.assertNotIn(str(draft.id), [item["id"] for item in list_response.data])
        detail_response = self.client.get(f"{self.list_url}{draft.id}/")
        self.assertEqual(detail_response.status_code, 404)

    def test_validate_assignee_skips_none(self):
        with patch("issues.permissions.service_get") as mock_get:
            validate_assignee(SimpleNamespace(auth="test-session"), self.workspace_id, None)
        mock_get.assert_not_called()

    def test_validate_sprint_assignment_skips_none(self):
        with patch("issues.sprint_guard.requests.get") as mock_get:
            validate_sprint_assignment(
                SimpleNamespace(auth="test-session"),
                self.workspace_id,
                self.project_id,
                None,
            )
        mock_get.assert_not_called()

    def test_invalid_assignee_filter_is_rejected(self):
        response = self.client.get(f"{self.list_url}?assignee_id=not-a-uuid")
        self.assertEqual(response.status_code, 400)
