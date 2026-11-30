import json
import time

import redis
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import DatabaseError, close_old_connections, transaction
from django.utils import timezone

from projects.models import ProjectEvent


def publish_one(client):
    with transaction.atomic():
        event = (
            ProjectEvent.objects.select_for_update(skip_locked=True)
            .filter(published_at__isnull=True)
            .order_by("created_at", "id")
            .first()
        )
        if event is None:
            return False
        client.xadd(
            settings.PROJECT_EVENTS_STREAM,
            {
                "event_id": str(event.id),
                "event_type": event.event_type,
                "occurred_at": event.created_at.isoformat(),
                "payload": json.dumps(event.payload),
            },
        )
        event.published_at = timezone.now()
        event.save(update_fields=["published_at"])
        return True


class Command(BaseCommand):
    help = "Publish pending project audit events to Redis Streams."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")

    def handle(self, *args, **options):
        client = redis.Redis.from_url(
            settings.PROJECT_EVENTS_REDIS_URL,
            decode_responses=True,
            socket_connect_timeout=3,
            socket_timeout=3,
        )
        try:
            while True:
                close_old_connections()
                try:
                    published = 0
                    for _ in range(100):
                        if not publish_one(client):
                            break
                        published += 1
                    if options["once"]:
                        return
                    time.sleep(0.1 if published == 100 else 2)
                except (redis.RedisError, DatabaseError):
                    if options["once"]:
                        raise
                    time.sleep(5)
        except KeyboardInterrupt:
            self.stdout.write("Project event publisher stopped.")
        finally:
            client.close()
