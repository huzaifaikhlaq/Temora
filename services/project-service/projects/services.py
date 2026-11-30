import re
import secrets

from django.db import IntegrityError, transaction

from rest_framework.exceptions import APIException

from .models import Board, Project, ProjectEvent

from .billing_client import (
    lock_workspace_quota,
    enforce_limit,
)


def generate_project_key(name):

    prefix = re.sub(
        r"[^A-Za-z0-9]",
        "",
        name,
    ).upper()[:6] or "PRJ"

    return f"{prefix}{secrets.token_hex(3).upper()}"


def create_project(workspace_id, user_id, data, key=None):

    for _ in range(5):

        generated_key = (
            key or generate_project_key(data["name"])
        )

        try:
            with transaction.atomic():

                lock_workspace_quota(
                    workspace_id,
                    "max_projects",
                )

                current_count = Project.objects.filter(
                    workspace_id=workspace_id,
                ).count()

                enforce_limit(
                    workspace_id=workspace_id,
                    resource="max_projects",
                    current_count=current_count,
                )

                project = Project.objects.create(
                    workspace_id=workspace_id,
                    created_by=user_id,
                    key=generated_key,
                    **data,
                )

                Board.objects.create(
                    workspace_id=workspace_id,
                    project=project,
                    name=f"{project.name} board"[:100],
                    description="Default Kanban board",
                    created_by=user_id,
                    is_default=True,
                )
                ProjectEvent.objects.create(
                    event_type="project.created",
                    payload={
                        "workspace_id": str(workspace_id),
                        "project_id": str(project.id),
                        "actor_id": str(user_id),
                        "previous": {},
                        "new": {
                            "key": project.key,
                            "name": project.name,
                            "status": project.status,
                            "category": project.category,
                        },
                    },
                )

                return project

        except IntegrityError:
            continue

    raise APIException(
        "Could not generate a unique project key."
    )


def update_project(project, data, actor_id):
    with transaction.atomic():
        project = Project.objects.select_for_update().get(pk=project.pk)
        def as_json_value(value):
            return value.isoformat() if hasattr(value, "isoformat") else value

        previous = {
            field: as_json_value(getattr(project, field))
            for field in data
        }
        for field, value in data.items():
            setattr(project, field, value)
        project.save()
        ProjectEvent.objects.create(
            event_type="project.updated",
            payload={
                "workspace_id": str(project.workspace_id),
                "project_id": str(project.id),
                "actor_id": str(actor_id),
                "previous": previous,
                "new": {
                    field: as_json_value(getattr(project, field))
                    for field in data
                },
            },
        )
    return project
