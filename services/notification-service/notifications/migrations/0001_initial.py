import uuid
from django.db import migrations, models
import django.utils.timezone


class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [
        migrations.CreateModel(
            name="NotificationCursor",
            fields=[
                ("name", models.CharField(max_length=80, primary_key=True, serialize=False)),
                ("last_stream_id", models.CharField(default="0-0", max_length=64)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
        ),
        migrations.CreateModel(
            name="NotificationEvent",
            fields=[
                ("event_id", models.CharField(max_length=100, primary_key=True, serialize=False)),
                ("event_type", models.CharField(max_length=100)),
                ("payload", models.JSONField(default=dict)),
                ("status", models.CharField(choices=[("pending", "Pending"), ("processed", "Processed"), ("failed", "Failed")], db_index=True, default="pending", max_length=12)),
                ("attempts", models.PositiveSmallIntegerField(default=0)),
                ("next_attempt_at", models.DateTimeField(db_index=True, default=django.utils.timezone.now)),
                ("last_error", models.CharField(blank=True, default="", max_length=200)),
                ("processed_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
        ),
        migrations.CreateModel(
            name="Notification",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("workspace_id", models.UUIDField(db_index=True)),
                ("recipient_id", models.UUIDField(db_index=True)),
                ("actor_id", models.UUIDField(blank=True, null=True)),
                ("notification_type", models.CharField(max_length=50)),
                ("title", models.CharField(max_length=180)),
                ("message", models.CharField(max_length=500)),
                ("related_resource_id", models.UUIDField(blank=True, null=True)),
                ("event_id", models.CharField(max_length=100)),
                ("is_read", models.BooleanField(db_index=True, default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={"ordering": ["-created_at", "-id"]},
        ),
        migrations.AddConstraint(
            model_name="notification",
            constraint=models.UniqueConstraint(fields=("event_id", "recipient_id", "notification_type"), name="unique_notification_event_recipient_type"),
        ),
        migrations.AddIndex(
            model_name="notification",
            index=models.Index(fields=["workspace_id", "recipient_id", "is_read", "-created_at"], name="notification_user_inbox_idx"),
        ),
    ]
