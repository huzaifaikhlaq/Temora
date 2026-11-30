import uuid

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("sprints", "0003_report_jobs")]

    operations = [
        migrations.CreateModel(
            name="SprintEvent",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("event_type", models.CharField(db_index=True, max_length=100)),
                ("payload", models.JSONField(default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("published_at", models.DateTimeField(blank=True, null=True)),
            ],
            options={"ordering": ["created_at", "id"]},
        ),
        migrations.AddIndex(
            model_name="sprintevent",
            index=models.Index(fields=["published_at", "created_at"], name="sprint_event_pending_idx"),
        ),
    ]
