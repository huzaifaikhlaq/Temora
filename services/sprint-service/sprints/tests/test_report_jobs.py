import uuid
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase
from rest_framework.exceptions import NotFound
from rest_framework.test import APIClient

from sprints.models import Sprint, SprintReportJob
from sprints.tasks import generate_report_job


class SprintReportJobTests(TestCase):
    def setUp(self):
        self.workspace_id = uuid.uuid4()
        self.project_id = uuid.uuid4()
        self.user_id = uuid.uuid4()
        self.sprint = Sprint.objects.create(
            workspace_id=self.workspace_id,
            project_id=self.project_id,
            number=1,
            name="Sprint 1",
            start_date=date.today(),
            end_date=date.today() + timedelta(days=13),
            created_by=self.user_id,
        )
        self.client = APIClient()
        self.client.force_authenticate(
            user=SimpleNamespace(id=self.user_id, is_authenticated=True),
            token="test-session",
        )

    @patch("sprints.views.scoped_sprint")
    @patch("sprints.tasks.generate_report_job.delay")
    def test_report_job_is_persisted_and_queued_after_creation(
        self,
        enqueue,
        scope,
    ):
        scope.return_value = (self.sprint, "owner")
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                f"/api/sprints/{self.sprint.id}/report-jobs/",
                {"format": "burndown-csv"},
                format="json",
            )
        self.assertEqual(response.status_code, 202)
        job = SprintReportJob.objects.get(pk=response.data["id"])
        self.assertEqual(job.status, SprintReportJob.Status.PENDING)
        enqueue.assert_called_once_with(str(job.id))

    def test_worker_persists_generated_content_and_status(self):
        job = SprintReportJob.objects.create(
            sprint=self.sprint,
            workspace_id=self.workspace_id,
            project_id=self.project_id,
            requested_by=self.user_id,
            report_format=SprintReportJob.Format.PDF,
        )
        with patch(
            "sprints.tasks._render_report",
            return_value=(b"report-bytes", "application/pdf", "sprint.pdf"),
        ):
            generate_report_job.run(str(job.id))
        job.refresh_from_db()
        self.assertEqual(job.status, SprintReportJob.Status.COMPLETED)
        self.assertEqual(bytes(job.content), b"report-bytes")
        self.assertEqual(job.filename, "sprint.pdf")

    @patch("sprints.views.scoped_sprint", side_effect=NotFound())
    def test_job_status_is_hidden_when_sprint_is_out_of_scope(self, scope):
        job = SprintReportJob.objects.create(
            sprint=self.sprint,
            workspace_id=self.workspace_id,
            project_id=self.project_id,
            requested_by=self.user_id,
            report_format=SprintReportJob.Format.PDF,
        )
        response = self.client.get(
            f"/api/sprints/{self.sprint.id}/report-jobs/{job.id}/"
        )
        self.assertEqual(response.status_code, 404)
