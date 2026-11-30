import uuid

from django.db import migrations, models
import django.db.models.deletion


CANONICAL = [
    ("backlog", "Backlog"),
    ("to_do", "To Do"),
    ("in_progress", "In Progress"),
    ("in_review", "In Review"),
    ("done", "Done"),
]


def initialize_workflows(apps, schema_editor):
    Issue = apps.get_model("issues", "Issue")
    Workflow = apps.get_model("issues", "IssueWorkflow")
    Status = apps.get_model("issues", "WorkflowStatus")
    Transition = apps.get_model("issues", "WorkflowTransition")
    db = schema_editor.connection.alias

    scopes = Issue.objects.using(db).values_list("workspace_id", "project_id").distinct()
    for workspace_id, project_id in scopes.iterator():
        workflow = Workflow.objects.using(db).create(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            project_id=project_id,
            name="Default workflow",
            created_by=uuid.UUID(int=0),
        )
        statuses = []
        for position, (category, label) in enumerate(CANONICAL):
            statuses.append(Status.objects.using(db).create(
                id=uuid.uuid4(),
                workflow=workflow,
                name=label,
                category=category,
                position=position,
                is_initial=category == "to_do",
            ))
        for source in statuses:
            for target in statuses:
                if source.pk != target.pk:
                    Transition.objects.using(db).create(
                        id=uuid.uuid4(), workflow=workflow, source=source, target=target,
                    )
        by_category = {status.category: status for status in statuses}
        for issue in Issue.objects.using(db).filter(workspace_id=workspace_id, project_id=project_id).iterator():
            issue.workflow_status_id = by_category[issue.status].pk
            issue.save(using=db, update_fields=["workflow_status"])


class Migration(migrations.Migration):
    dependencies = [("issues", "0002_issueattachment_issuecounter_and_more")]

    operations = [
        migrations.CreateModel(
            name="IssueWorkflow",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("workspace_id", models.UUIDField(db_index=True)),
                ("project_id", models.UUIDField(db_index=True)),
                ("name", models.CharField(default="Default workflow", max_length=100)),
                ("created_by", models.UUIDField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
        ),
        migrations.AddConstraint(
            model_name="issueworkflow",
            constraint=models.UniqueConstraint(fields=("workspace_id", "project_id"), name="one_issue_workflow_per_project"),
        ),
        migrations.CreateModel(
            name="WorkflowStatus",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("name", models.CharField(max_length=80)),
                ("category", models.CharField(choices=[("backlog", "Backlog"), ("to_do", "To Do"), ("in_progress", "In Progress"), ("in_review", "In Review"), ("done", "Done")], max_length=12)),
                ("position", models.PositiveSmallIntegerField(default=0)),
                ("is_initial", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("workflow", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="statuses", to="issues.issueworkflow")),
            ],
            options={"ordering": ["position", "created_at"]},
        ),
        migrations.AddConstraint(
            model_name="workflowstatus",
            constraint=models.UniqueConstraint(fields=("workflow", "name"), name="unique_workflow_status_name"),
        ),
        migrations.AddConstraint(
            model_name="workflowstatus",
            constraint=models.UniqueConstraint(fields=("workflow", "position"), name="unique_workflow_status_position"),
        ),
        migrations.AddConstraint(
            model_name="workflowstatus",
            constraint=models.UniqueConstraint(condition=models.Q(("is_initial", True)), fields=("workflow",), name="one_initial_status_per_workflow"),
        ),
        migrations.CreateModel(
            name="WorkflowTransition",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("source", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="outgoing_transitions", to="issues.workflowstatus")),
                ("target", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="incoming_transitions", to="issues.workflowstatus")),
                ("workflow", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="transitions", to="issues.issueworkflow")),
            ],
        ),
        migrations.AddConstraint(
            model_name="workflowtransition",
            constraint=models.UniqueConstraint(fields=("source", "target"), name="unique_workflow_transition"),
        ),
        migrations.AddConstraint(
            model_name="workflowtransition",
            constraint=models.CheckConstraint(condition=~models.Q(("source", models.F("target"))), name="workflow_transition_not_self"),
        ),
        migrations.AddField(
            model_name="issue",
            name="workflow_status",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="issues", to="issues.workflowstatus"),
        ),
        migrations.RunPython(initialize_workflows, migrations.RunPython.noop),
    ]
