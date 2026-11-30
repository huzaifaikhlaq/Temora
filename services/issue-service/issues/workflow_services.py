from django.db import IntegrityError, transaction
from rest_framework.exceptions import ValidationError

from .models import Issue, IssueWorkflow, WorkflowStatus, WorkflowTransition


DEFAULT_STATUSES = [
    (Issue.Status.BACKLOG, "Backlog"),
    (Issue.Status.TODO, "To Do"),
    (Issue.Status.PROGRESS, "In Progress"),
    (Issue.Status.REVIEW, "In Review"),
    (Issue.Status.DONE, "Done"),
]


def ensure_default_workflow(workspace_id, project_id, created_by):
    """Create the canonical workflow lazily for projects with no issues yet."""
    try:
        with transaction.atomic():
            workflow, created = IssueWorkflow.objects.get_or_create(
                workspace_id=workspace_id,
                project_id=project_id,
                defaults={"created_by": created_by},
            )
            if created:
                statuses = []
                for position, (category, name) in enumerate(DEFAULT_STATUSES):
                    statuses.append(WorkflowStatus.objects.create(
                        workflow=workflow,
                        name=name,
                        category=category,
                        position=position,
                        is_initial=category == Issue.Status.TODO,
                    ))
                WorkflowTransition.objects.bulk_create([
                    WorkflowTransition(workflow=workflow, source=source, target=target)
                    for source in statuses
                    for target in statuses
                    if source.id != target.id
                ])
            return workflow
    except IntegrityError:
        return IssueWorkflow.objects.get(workspace_id=workspace_id, project_id=project_id)


def status_for_issue(workspace_id, project_id, created_by, values, current=None):
    workflow = ensure_default_workflow(workspace_id, project_id, created_by)
    requested_id = values.pop("workflow_status_id", None)

    if requested_id:
        target = WorkflowStatus.objects.filter(workflow=workflow, id=requested_id).first()
        if target is None:
            raise ValidationError({"workflow_status_id": "Status must belong to this project workflow."})
    else:
        category = values.get("status", current.status if current else Issue.Status.TODO)
        target = None
        if current and current.workflow_status_id and current.workflow_status.category == category:
            target = current.workflow_status
        if target is None:
            target = WorkflowStatus.objects.filter(workflow=workflow, category=category).order_by("-is_initial", "position").first()
        if target is None:
            raise ValidationError({"status": "No workflow status uses this canonical category."})

    if current and current.workflow_status_id and current.workflow_status_id != target.id:
        allowed = WorkflowTransition.objects.filter(
            workflow=workflow,
            source_id=current.workflow_status_id,
            target=target,
        ).exists()
        if not allowed:
            raise ValidationError({"workflow_status_id": "This workflow transition is not allowed."})

    values["workflow_status"] = target
    values["status"] = target.category
    return values
