
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Project, ProjectEvent
from .permissions import require_workspace_access
from .serializers import (
    ProjectSerializer,
    ProjectCreateSerializer,
    ProjectUpdateSerializer,
    BoardSerializer,
    BoardWriteSerializer,
)
from .models import Board
from .services import create_project, update_project


class Health(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"status": "ok"})


class ProjectListCreate(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        require_workspace_access(request, workspace_id)

        projects = Project.objects.filter(
            workspace_id=workspace_id
        ).order_by("-created_at")

        return Response(
            ProjectSerializer(projects, many=True).data
        )

    def post(self, request, workspace_id):
        require_workspace_access(
            request,
            workspace_id,
            manage=True,
        )

        serializer = ProjectCreateSerializer(
            data=request.data
        )
        serializer.is_valid(raise_exception=True)

        project = create_project(
            workspace_id=workspace_id,
            user_id=request.user.id,
            data=serializer.validated_data,
        )

        return Response(
            ProjectSerializer(project).data,
            status=status.HTTP_201_CREATED,
        )


class ProjectDetail(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, project_id):
        require_workspace_access(request, workspace_id)

        project = get_object_or_404(
            Project,
            id=project_id,
            workspace_id=workspace_id,
        )

        return Response(
            ProjectSerializer(project).data
        )

    def patch(self, request, workspace_id, project_id):
        require_workspace_access(
            request,
            workspace_id,
            manage=True,
        )

        project = get_object_or_404(
            Project,
            id=project_id,
            workspace_id=workspace_id,
        )

        if project.archived_at:
            raise ValidationError(
                "Restore the project before editing it."
            )

        serializer = ProjectUpdateSerializer(
            data=request.data
        )
        serializer.is_valid(raise_exception=True)

        project = update_project(
            project,
            serializer.validated_data,
            request.user.id,
        )

        return Response(
            ProjectSerializer(project).data
        )


class ProjectArchive(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, project_id):
        require_workspace_access(
            request,
            workspace_id,
            manage=True,
        )

        with transaction.atomic():
            project = get_object_or_404(
                Project.objects.select_for_update(),
                id=project_id,
                workspace_id=workspace_id,
            )

            if project.archived_at is None:
                project.archived_at = timezone.now()
                project.save(
                    update_fields=["archived_at", "updated_at"]
                )
                ProjectEvent.objects.create(
                    event_type="project.updated",
                    payload={
                        "workspace_id": str(project.workspace_id),
                        "project_id": str(project.id),
                        "actor_id": str(request.user.id),
                        "previous": {"archived": False},
                        "new": {"archived": True},
                    },
                )

        return Response(
            ProjectSerializer(project).data
        )


class ProjectRestore(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, project_id):
        require_workspace_access(
            request,
            workspace_id,
            manage=True,
        )

        with transaction.atomic():
            project = get_object_or_404(
                Project.objects.select_for_update(),
                id=project_id,
                workspace_id=workspace_id,
            )

            if project.archived_at is not None:
                project.archived_at = None
                project.save(
                    update_fields=["archived_at", "updated_at"]
                )
                ProjectEvent.objects.create(
                    event_type="project.updated",
                    payload={
                        "workspace_id": str(project.workspace_id),
                        "project_id": str(project.id),
                        "actor_id": str(request.user.id),
                        "previous": {"archived": True},
                        "new": {"archived": False},
                    },
                )

        return Response(
            ProjectSerializer(project).data
        )


def ensure_default_board(project):
    board, _ = Board.objects.get_or_create(
        project=project,
        is_default=True,
        defaults={
            "workspace_id": project.workspace_id,
            "name": f"{project.name} board"[:100],
            "description": "Default Kanban board",
            "created_by": project.created_by,
        },
    )
    return board


class ProjectBoardCollection(APIView):
    permission_classes = [IsAuthenticated]

    def get_project(self, request, workspace_id, project_id, manage=False):
        role = require_workspace_access(request, workspace_id, manage=manage)
        project = get_object_or_404(Project, id=project_id, workspace_id=workspace_id)
        if project.archived_at and manage:
            raise ValidationError("Restore the project before changing board configuration.")
        return project, role

    def get(self, request, workspace_id, project_id):
        project, _ = self.get_project(request, workspace_id, project_id)
        ensure_default_board(project)
        boards = Board.objects.filter(project=project, workspace_id=workspace_id)
        return Response(BoardSerializer(boards, many=True).data)

    def post(self, request, workspace_id, project_id):
        project, _ = self.get_project(request, workspace_id, project_id, manage=True)
        serializer = BoardWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        board = Board.objects.create(
            workspace_id=workspace_id,
            project=project,
            created_by=request.user.id,
            **serializer.validated_data,
        )
        return Response(BoardSerializer(board).data, status=status.HTTP_201_CREATED)


class ProjectBoardDetail(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, project_id, board_id):
        require_workspace_access(request, workspace_id)
        project = get_object_or_404(Project, id=project_id, workspace_id=workspace_id)
        board = get_object_or_404(Board, id=board_id, project=project, workspace_id=workspace_id)
        return Response(BoardSerializer(board).data)

    def patch(self, request, workspace_id, project_id, board_id):
        require_workspace_access(request, workspace_id, manage=True)
        project = get_object_or_404(Project, id=project_id, workspace_id=workspace_id)
        if project.archived_at:
            raise ValidationError("Restore the project before changing board configuration.")
        board = get_object_or_404(Board, id=board_id, project=project, workspace_id=workspace_id)
        serializer = BoardWriteSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        for field, value in serializer.validated_data.items():
            setattr(board, field, value)
        board.save()
        return Response(BoardSerializer(board).data)

    def delete(self, request, workspace_id, project_id, board_id):
        require_workspace_access(request, workspace_id, manage=True)
        project = get_object_or_404(Project, id=project_id, workspace_id=workspace_id)
        if project.archived_at:
            raise ValidationError("Restore the project before changing board configuration.")
        board = get_object_or_404(Board, id=board_id, project=project, workspace_id=workspace_id)
        if board.is_default:
            raise ValidationError("The default project board cannot be deleted.")
        board.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
