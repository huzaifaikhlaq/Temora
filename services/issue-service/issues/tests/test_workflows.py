import uuid
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from issues.models import Issue, IssueWorkflow, WorkflowStatus, WorkflowTransition
from issues.workflow_services import ensure_default_workflow, status_for_issue


class WorkflowServiceTests(TestCase):
    def setUp(self):
        self.workspace_id = uuid.uuid4()
        self.project_id = uuid.uuid4()
        self.actor_id = uuid.uuid4()
        self.workflow = ensure_default_workflow(self.workspace_id, self.project_id, self.actor_id)
        self.todo = self.workflow.statuses.get(category=Issue.Status.TODO)
        self.done = self.workflow.statuses.get(category=Issue.Status.DONE)
        self.issue = Issue.objects.create(
            workspace_id=self.workspace_id,
            project_id=self.project_id,
            reporter_id=self.actor_id,
            number=1,
            key="TEM-1",
            title="Workflow test",
            status=Issue.Status.TODO,
            workflow_status=self.todo,
        )

    def test_default_workflow_has_canonical_statuses_and_transitions(self):
        self.assertEqual(self.workflow.statuses.count(), 5)
        self.assertTrue(WorkflowTransition.objects.filter(source=self.todo, target=self.done).exists())

    def test_custom_status_keeps_canonical_category(self):
        qa = WorkflowStatus.objects.create(
            workflow=self.workflow,
            name="QA Testing",
            category=Issue.Status.REVIEW,
            position=5,
        )
        WorkflowTransition.objects.create(workflow=self.workflow, source=self.todo, target=qa)
        values = status_for_issue(
            self.workspace_id,
            self.project_id,
            self.actor_id,
            {"workflow_status_id": qa.id},
            self.issue,
        )
        self.assertEqual(values["workflow_status"], qa)
        self.assertEqual(values["status"], Issue.Status.REVIEW)

    def test_transition_not_in_workflow_is_rejected(self):
        WorkflowTransition.objects.filter(source=self.todo, target=self.done).delete()
        with self.assertRaises(ValidationError):
            status_for_issue(
                self.workspace_id,
                self.project_id,
                self.actor_id,
                {"workflow_status_id": self.done.id},
                self.issue,
            )


class WorkflowPermissionTests(TestCase):
    def setUp(self):
        self.workspace_id = uuid.uuid4()
        self.project_id = uuid.uuid4()
        self.user_id = uuid.uuid4()
        self.client = APIClient()
        self.client.force_authenticate(
            user=SimpleNamespace(id=self.user_id, is_authenticated=True),
            token="test-session",
        )
        self.role = "member"
        self.patcher = patch(
            "issues.workflow_views.require_scope",
            side_effect=self.scope,
        )
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.url = f"/api/workspaces/{self.workspace_id}/projects/{self.project_id}/workflow/statuses/"

    def scope(self, request, workspace_id, project_id, write=False, include_role=False):
        if workspace_id != self.workspace_id or project_id != self.project_id:
            from rest_framework.exceptions import NotFound
            raise NotFound()
        return ({"id": str(project_id)}, self.role) if include_role else {"id": str(project_id)}

    def test_member_cannot_configure_statuses(self):
        response = self.client.post(
            self.url,
            {"name": "QA Testing", "category": "in_review"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_manager_can_create_custom_status(self):
        self.role = "admin"
        response = self.client.post(
            self.url,
            {"name": "QA Testing", "category": "in_review"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["name"], "QA Testing")
