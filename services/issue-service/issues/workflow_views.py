from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Issue, IssueWorkflow, WorkflowStatus, WorkflowTransition
from .permissions import require_scope
from .workflow_services import ensure_default_workflow
from .workflow_serializers import (
    WorkflowSerializer,
    WorkflowStatusSerializer,
    WorkflowStatusWriteSerializer,
)


def get_workflow(request, workspace_id, project_id, manage=False):
    _, role = require_scope(
        request, workspace_id, project_id, write=manage, include_role=True
    )
    if manage and role not in ("owner", "admin"):
        raise PermissionDenied(
            "Only workspace owners and admins can configure workflows."
        )
    return ensure_default_workflow(workspace_id, project_id, request.user.id)


def save_transitions(status_obj, status_ids):
    if status_ids is None:
        return
    targets = list(
        WorkflowStatus.objects.filter(workflow=status_obj.workflow, id__in=status_ids)
    )
    if len(targets) != len(status_ids):
        raise ValidationError(
            {
                "allowed_next_status_ids": "Every target must belong to this project workflow."
            }
        )
    WorkflowTransition.objects.filter(
        workflow=status_obj.workflow, source=status_obj
    ).delete()
    WorkflowTransition.objects.bulk_create(
        [
            WorkflowTransition(
                workflow=status_obj.workflow, source=status_obj, target=target
            )
            for target in targets
            if target.id != status_obj.id
        ]
    )


class ProjectWorkflow(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, project_id):
        workflow = get_workflow(request, workspace_id, project_id)
        data = dict(WorkflowSerializer(workflow).data)
        data["can_manage"] = require_scope(
            request,
            workspace_id,
            project_id,
            include_role=True,
        )[1] in ("owner", "admin")
        return Response(data)


class WorkflowStatusCollection(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, project_id):
        workflow = get_workflow(request, workspace_id, project_id)
        return Response(
            WorkflowStatusSerializer(workflow.statuses.all(), many=True).data
        )

    def post(self, request, workspace_id, project_id):
        workflow = get_workflow(request, workspace_id, project_id, manage=True)
        serializer = WorkflowStatusWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        allowed_ids = values.pop("allowed_next_status_ids", None)
        position = values.pop("position", workflow.statuses.count())
        is_initial = values.pop("is_initial", False)
        if is_initial and workflow.statuses.filter(is_initial=True).exists():
            raise ValidationError(
                {"is_initial": "This workflow already has an initial status."}
            )
        with transaction.atomic():
            statuses = list(workflow.statuses.order_by("position", "created_at"))
            if position > len(statuses):
                raise ValidationError(
                    {"position": "Position must be within the workflow."}
                )
            for item in statuses:
                item.position += len(statuses) + 1
            WorkflowStatus.objects.bulk_update(statuses, ["position"])
            status_obj = WorkflowStatus.objects.create(
                workflow=workflow,
                position=position,
                is_initial=is_initial,
                **values,
            )
            for index, item in enumerate(statuses):
                item.position = index if index < position else index + 1
            WorkflowStatus.objects.bulk_update(statuses, ["position"])
            if allowed_ids is None:
                allowed_ids = [
                    item.id
                    for item in workflow.statuses.all()
                    if item.id != status_obj.id
                ]
            save_transitions(status_obj, allowed_ids)
            for source in workflow.statuses.exclude(pk=status_obj.pk):
                WorkflowTransition.objects.get_or_create(
                    workflow=workflow,
                    source=source,
                    target=status_obj,
                )
        status_obj.refresh_from_db()
        return Response(
            WorkflowStatusSerializer(status_obj).data, status=status.HTTP_201_CREATED
        )


class WorkflowStatusDetail(APIView):
    permission_classes = [IsAuthenticated]

    def get_status(self, request, workspace_id, project_id, status_id, manage=False):
        workflow = get_workflow(request, workspace_id, project_id, manage=manage)
        return get_object_or_404(WorkflowStatus, workflow=workflow, id=status_id)

    def patch(self, request, workspace_id, project_id, status_id):
        status_obj = self.get_status(
            request, workspace_id, project_id, status_id, manage=True
        )
        serializer = WorkflowStatusWriteSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        allowed_ids = values.pop("allowed_next_status_ids", None)
        position = values.pop("position", None)
        is_initial = values.pop("is_initial", None)
        with transaction.atomic():
            old_category = status_obj.category
            if is_initial is True:
                WorkflowStatus.objects.filter(workflow=status_obj.workflow).exclude(
                    pk=status_obj.pk
                ).update(is_initial=False)
                status_obj.is_initial = True
            elif is_initial is False and status_obj.is_initial:
                raise ValidationError(
                    {"is_initial": "A workflow must keep one initial status."}
                )
            for name, value in values.items():
                setattr(status_obj, name, value)
            if position is not None:
                statuses = list(
                    status_obj.workflow.statuses.exclude(pk=status_obj.pk).order_by(
                        "position", "created_at"
                    )
                )
                if position > len(statuses):
                    raise ValidationError(
                        {"position": "Position must be within the workflow."}
                    )
                all_statuses = [status_obj, *statuses]
                for item in all_statuses:
                    item.position += len(all_statuses) + 1
                WorkflowStatus.objects.bulk_update(all_statuses, ["position"])
                statuses.insert(position, status_obj)
                for index, item in enumerate(statuses):
                    item.position = index
                WorkflowStatus.objects.bulk_update(statuses, ["position"])
            status_obj.save()
            if status_obj.category != old_category:
                Issue.objects.filter(workflow_status=status_obj).update(
                    status=status_obj.category
                )
            save_transitions(status_obj, allowed_ids)
        status_obj.refresh_from_db()
        return Response(WorkflowStatusSerializer(status_obj).data)

    def delete(self, request, workspace_id, project_id, status_id):
        status_obj = self.get_status(
            request, workspace_id, project_id, status_id, manage=True
        )
        if status_obj.is_initial:
            raise ValidationError("The initial workflow status cannot be deleted.")
        if Issue.objects.filter(
            workspace_id=workspace_id, project_id=project_id, workflow_status=status_obj
        ).exists():
            raise ValidationError(
                "Reassign issues before deleting this workflow status."
            )
        status_obj.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
