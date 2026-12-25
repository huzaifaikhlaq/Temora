
import uuid

from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase

from rest_framework.exceptions import NotFound
from rest_framework.test import APIClient

from projects.models import Board, Project, ProjectEvent

class ProjectAPITests(TestCase):

    def setUp(self):
        self.workspace_id = uuid.uuid4()
        self.other_workspace_id = uuid.uuid4()
        self.user_id = uuid.uuid4()

        self.role = "owner"

        self.client = APIClient()

        self.client.force_authenticate(
            user=SimpleNamespace(
                id=self.user_id,
                is_authenticated=True,
            ),
            token="test-session",
        )

        # Stub only the external Workspace Service request.
        patcher = patch(
            "projects.permissions.workspace_role",
            side_effect=self.role_for_request,
        )
        patcher.start()
        self.addCleanup(patcher.stop)

        billing_patcher = patch("projects.services.enforce_limit")
        billing_patcher.start()
        self.addCleanup(billing_patcher.stop)

        self.list_url = (
            f"/api/workspaces/{self.workspace_id}/projects/"
        )

    def role_for_request(self, request, workspace_id):
        if workspace_id != self.workspace_id:
            raise NotFound("Workspace not found.")

        if self.role is None:
            raise NotFound("Workspace not found.")

        return self.role

    def make_project(self, workspace_id=None):
        return Project.objects.create(
            workspace_id=workspace_id or self.workspace_id,
            created_by=self.user_id,
            key=uuid.uuid4().hex[:10].upper(),
            name="Temora Platform",
        )

    def detail_url(self, project):
        return (
            f"/api/workspaces/{self.workspace_id}"
            f"/projects/{project.id}/"
        )

    def test_owner_can_create_project(self):
        response = self.client.post(
            self.list_url,
            {
                "name": "Mobile Application",
                "category": "Mobile Engineering",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)

        project = Project.objects.get(
            id=response.data["id"]
        )

        self.assertEqual(
            project.workspace_id,
            self.workspace_id,
        )

        self.assertEqual(
            project.created_by,
            self.user_id,
        )
        self.assertTrue(Board.objects.filter(project=project, is_default=True).exists())
        event = ProjectEvent.objects.get(event_type="project.created")
        self.assertEqual(event.payload["project_id"], str(project.id))

    def test_default_board_is_created_for_existing_project_on_read(self):
        project = self.make_project()
        response = self.client.get(f"{self.detail_url(project)}boards/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertTrue(response.data[0]["is_default"])

    def test_board_ids_cannot_cross_workspace_or_project_scope(self):
        project = self.make_project()
        other_project = self.make_project(workspace_id=self.other_workspace_id)
        foreign_board = Board.objects.create(
            workspace_id=self.other_workspace_id,
            project=other_project,
            name="Private board",
            created_by=self.user_id,
        )
        response = self.client.get(f"{self.detail_url(project)}boards/{foreign_board.id}/")
        self.assertEqual(response.status_code, 404)

    def test_viewer_cannot_create_board(self):
        self.role = "viewer"
        project = self.make_project()
        response = self.client.post(
            f"{self.detail_url(project)}boards/",
            {"name": "Extra board", "description": ""},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_viewer_cannot_create_project(self):
        self.role = "viewer"

        response = self.client.post(
            self.list_url,
            {"name": "Private Project"},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_member_can_read_project(self):
        self.role = "member"
        project = self.make_project()

        response = self.client.get(
            self.detail_url(project)
        )

        self.assertEqual(response.status_code, 200)

    def test_member_cannot_update_project(self):
        self.role = "member"
        project = self.make_project()

        response = self.client.patch(
            self.detail_url(project),
            {"name": "Changed Name"},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_stranger_cannot_list_projects(self):
        self.role = None

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, 404)

    def test_cross_workspace_project_is_hidden(self):
        project = self.make_project(
            workspace_id=self.other_workspace_id
        )

        response = self.client.get(
            self.detail_url(project)
        )

        self.assertEqual(response.status_code, 404)

    def test_project_list_is_tenant_scoped(self):
        own = self.make_project()
        other = self.make_project(
            workspace_id=self.other_workspace_id
        )

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, 200)

        ids = {item["id"] for item in response.data}

        self.assertIn(str(own.id), ids)
        self.assertNotIn(str(other.id), ids)

    def test_owner_can_update_project(self):
        project = self.make_project()

        response = self.client.patch(
            self.detail_url(project),
            {"name": "Updated Project"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        project.refresh_from_db()
        self.assertEqual(
            project.name,
            "Updated Project",
        )
        event = ProjectEvent.objects.get(event_type="project.updated")
        self.assertEqual(event.payload["previous"]["name"], "Temora Platform")
        self.assertEqual(event.payload["new"]["name"], "Updated Project")

    def test_invalid_progress_is_rejected(self):
        project = self.make_project()

        response = self.client.patch(
            self.detail_url(project),
            {"progress": 150},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_archive_and_restore(self):
        project = self.make_project()

        base = self.detail_url(project)

        archive = self.client.post(
            f"{base}archive/",
            {},
            format="json",
        )

        self.assertEqual(archive.status_code, 200)

        project.refresh_from_db()
        self.assertIsNotNone(project.archived_at)

        restore = self.client.post(
            f"{base}restore/",
            {},
            format="json",
        )

        self.assertEqual(restore.status_code, 200)

        project.refresh_from_db()
        self.assertIsNone(project.archived_at)

    def test_unauthenticated_user_is_rejected(self):
        response = APIClient().get(self.list_url)

        self.assertEqual(response.status_code, 401)
