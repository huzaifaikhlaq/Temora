import uuid

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("sprints", "0002_sprint_retrospective_phase")]

    operations = [
        migrations.CreateModel(
            name="SprintReportJob",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("workspace_id", models.UUIDField(db_index=True)),
                ("project_id", models.UUIDField(db_index=True)),
                ("requested_by", models.UUIDField(db_index=True)),
                ("report_format", models.CharField(choices=[("md", "Markdown"), ("pdf", "PDF"), ("data", "JSON data"), ("burndown-csv", "Burndown CSV"), ("burndown-pdf", "Burndown PDF")], max_length=20)),
                ("status", models.CharField(choices=[("pending", "Pending"), ("processing", "Processing"), ("completed", "Completed"), ("failed", "Failed")], db_index=True, default="pending", max_length=12)),
                ("content_type", models.CharField(blank=True, default="", max_length=100)),
                ("filename", models.CharField(blank=True, default="", max_length=160)),
                ("content", models.BinaryField(blank=True, null=True)),
                ("attempts", models.PositiveSmallIntegerField(default=0)),
                ("error", models.CharField(blank=True, default="", max_length=500)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("completed_at", models.DateTimeField(blank=True, null=True)),
                ("sprint", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="report_jobs", to="sprints.sprint")),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.AddIndex(
            model_name="sprintreportjob",
            index=models.Index(fields=["workspace_id", "created_at"], name="sprint_report_scope_idx"),
        ),
        migrations.AddIndex(
            model_name="sprintreportjob",
            index=models.Index(fields=["status", "updated_at"], name="sprint_report_status_idx"),
        ),
    ]
