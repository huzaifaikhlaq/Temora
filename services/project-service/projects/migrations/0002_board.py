import uuid

from django.db import migrations, models
import django.db.models.deletion


def create_default_boards(apps, schema_editor):
    Project = apps.get_model("projects", "Project")
    Board = apps.get_model("projects", "Board")
    for project in Project.objects.all().iterator():
        Board.objects.get_or_create(
            project_id=project.id,
            is_default=True,
            defaults={
                "workspace_id": project.workspace_id,
                "name": f"{project.name} board"[:100],
                "description": "Default Kanban board",
                "created_by": project.created_by,
            },
        )


class Migration(migrations.Migration):
    dependencies = [("projects", "0001_initial")]

    operations = [
        migrations.CreateModel(
            name="Board",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("workspace_id", models.UUIDField(db_index=True)),
                ("name", models.CharField(max_length=100)),
                ("description", models.TextField(blank=True, default="")),
                ("created_by", models.UUIDField(db_index=True)),
                ("is_default", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("project", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="boards", to="projects.project")),
            ],
            options={"ordering": ["-is_default", "created_at"]},
        ),
        migrations.AddConstraint(
            model_name="board",
            constraint=models.UniqueConstraint(condition=models.Q(("is_default", True)), fields=("project",), name="one_default_board_per_project"),
        ),
        migrations.AddIndex(
            model_name="board",
            index=models.Index(fields=["workspace_id", "project"], name="board_project_scope_idx"),
        ),
        migrations.RunPython(create_default_boards, migrations.RunPython.noop),
    ]
