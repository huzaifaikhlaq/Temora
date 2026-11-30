import uuid
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Avg
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone

from rest_framework import status
from rest_framework.exceptions import (
    NotFound,
    PermissionDenied,
    ValidationError,
)
from rest_framework.permissions import (
    AllowAny,
    IsAuthenticated,
)
from rest_framework.response import Response
from rest_framework.views import APIView

from .issue_client import (
    get_sprint_completion_issues,
    get_sprint_issues,
    rollover_issues,
)

from .models import (
    Sprint,
    RetrospectiveNote,
    RetrospectiveVote,
    RetrospectiveComment,
    SprintParticipation,
    BurndownSnapshot,
    SprintReportJob,
    SprintEvent,
)

from .permissions import (
    require_scope,
    validate_assignee,
    service_get,
)

from .serializers import (
    SprintSerializer,
    SprintWriteSerializer,
    CompleteSprintSerializer,
    RetrospectiveNoteSerializer,
    RetrospectiveNoteWriteSerializer,
    RetrospectiveCommentSerializer,
    CommentWriteSerializer,
    ParticipationWriteSerializer,
    ParticipationSerializer,
    BurndownSerializer,
)

from .services import (
    calculate_metrics,
    create_sprint,
    store_snapshot,
    build_report_markdown,
    build_report_pdf,
    build_burndown_report_data,
    build_burndown_csv,
    build_burndown_pdf,
    extract_ai_themes,
)


def scoped_sprint(request, sprint_id, write=False, manage=False):
    sprint = get_object_or_404(
        Sprint,
        pk=sprint_id,
    )

    role = require_scope(
        request,
        sprint.workspace_id,
        sprint.project_id,
        write=write,
        manage=manage,
    )

    return sprint, role


def get_note(sprint, note_id):
    return get_object_or_404(
        RetrospectiveNote,
        pk=note_id,
        sprint=sprint,
    )


def serialized_notes(sprint, user_id):
    notes = (
        sprint.notes
        .prefetch_related("votes", "comments")
        .order_by("created_at")
    )

    return RetrospectiveNoteSerializer(
        notes,
        many=True,
        context={"user_id": user_id},
    ).data


def workspace_member_ids(request, workspace_id):
    members = service_get(
        request,
        settings.WORKSPACE_API_URL,
        f"workspaces/{workspace_id}/members/",
    )
    if not isinstance(members, list):
        raise ValidationError("Workspace members could not be resolved.")
    try:
        return sorted({str(uuid.UUID(str(member["user_id"]))) for member in members})
    except (KeyError, TypeError, ValueError) as error:
        raise ValidationError("Workspace member data is invalid.") from error


class Health(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"status": "ok"})


class SprintCollection(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, project_id):
        require_scope(request, workspace_id, project_id)

        sprints = Sprint.objects.filter(
            workspace_id=workspace_id,
            project_id=project_id,
        ).order_by("-number")

        return Response(
            SprintSerializer(sprints[:200], many=True).data
        )

    def post(self, request, workspace_id, project_id):
        require_scope(
            request,
            workspace_id,
            project_id,
            manage=True,
        )

        serializer = SprintWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        sprint = create_sprint(
            workspace_id,
            project_id,
            request.user.id,
            serializer.validated_data,
        )

        return Response(
            SprintSerializer(sprint).data,
            status=status.HTTP_201_CREATED,
        )


class SprintDetail(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, sprint_id):
        sprint, _ = scoped_sprint(request, sprint_id)

        return Response(
            SprintSerializer(sprint).data
        )

    def patch(self, request, sprint_id):
        sprint, _ = scoped_sprint(
            request,
            sprint_id,
            manage=True,
        )

        serializer = SprintWriteSerializer(
            instance=sprint,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            sprint = (
                Sprint.objects
                .select_for_update()
                .get(pk=sprint_id)
            )

            if sprint.status not in (
                Sprint.Status.PLANNED,
                Sprint.Status.ACTIVE,
            ):
                raise ValidationError(
                    "This sprint can no longer be edited."
                )

            for field, value in serializer.validated_data.items():
                setattr(sprint, field, value)

            sprint.full_clean()
            sprint.save()

        return Response(
            SprintSerializer(sprint).data
        )


class SprintStart(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, sprint_id):
        sprint, _ = scoped_sprint(
            request,
            sprint_id,
            manage=True,
        )
        recipients = workspace_member_ids(request, sprint.workspace_id)

        # Fetch before the local database transaction.
        issues = get_sprint_issues(sprint)
        metrics = calculate_metrics(issues)

        with transaction.atomic():
            sprint = (
                Sprint.objects
                .select_for_update()
                .get(pk=sprint_id)
            )

            if sprint.status != Sprint.Status.PLANNED:
                raise ValidationError(
                    "Only planned sprints can be started."
                )

            if Sprint.objects.filter(
                project_id=sprint.project_id,
                status__in=[
                    Sprint.Status.ACTIVE,
                    Sprint.Status.COMPLETING,
                ],
            ).exclude(pk=sprint.pk).exists():
                raise ValidationError(
                    "Another sprint is already running."
                )

            sprint.status = Sprint.Status.ACTIVE
            sprint.started_at = timezone.now()
            sprint.committed_points = metrics["total_points"]
            sprint.committed_issues = metrics["total_issues"]

            sprint.save(
                update_fields=[
                    "status",
                    "started_at",
                    "committed_points",
                    "committed_issues",
                    "updated_at",
                ]
            )

            store_snapshot(sprint, issues=issues)
            SprintEvent.objects.create(
                event_type="sprint.started",
                payload={
                    "workspace_id": str(sprint.workspace_id),
                    "project_id": str(sprint.project_id),
                    "sprint_id": str(sprint.id),
                    "actor_id": str(request.user.id),
                    "recipient_ids": recipients,
                    "message": f"Sprint {sprint.name} started.",
                },
            )

        return Response(
            SprintSerializer(sprint).data
        )


class SprintMetrics(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, sprint_id):
        sprint, _ = scoped_sprint(request, sprint_id)

        if sprint.status == Sprint.Status.COMPLETED:
            return Response({
                "metrics": sprint.completion_snapshot.get(
                    "metrics", {}
                ),
                "committed_points": sprint.committed_points,
                "committed_issues": sprint.committed_issues,
                "completed_points": sprint.completed_points,
                "carryover_points": sprint.carryover_points,
            })

        issues = get_sprint_issues(sprint)

        metrics = calculate_metrics(issues)
        metrics["velocity_percent"] = (
            round(
                100 * metrics["completed_points"]
                / sprint.committed_points,
                1,
            )
            if sprint.committed_points
            else 0
        )

        return Response({
            "metrics": metrics,
            "committed_points": sprint.committed_points,
            "committed_issues": sprint.committed_issues,
        })


class SprintCompletion(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, sprint_id):
        sprint, _ = scoped_sprint(request, sprint_id)

        if sprint.status == Sprint.Status.COMPLETED:
            target_sprint_id = (
                sprint.completion_snapshot or {}
            ).get("target_sprint_id")
            destination = None
            if target_sprint_id:
                destination = Sprint.objects.filter(
                    pk=target_sprint_id,
                    workspace_id=sprint.workspace_id,
                    project_id=sprint.project_id,
                ).values(
                    "id", "name", "status", "capacity_points",
                    "start_date", "end_date",
                ).first()

            return Response({
                "sprint": SprintSerializer(sprint).data,
                "snapshot": sprint.completion_snapshot,
                "destination": destination,
            })

        if sprint.status == Sprint.Status.COMPLETING:
            completion_data = get_sprint_completion_issues(sprint)
            issues = completion_data.get("issues", [])
            metrics = calculate_metrics(issues)
            metrics["velocity_percent"] = (
                round(
                    100 * metrics["completed_points"]
                    / sprint.committed_points,
                    1,
                )
                if sprint.committed_points
                else 0
            )
            target_sprint_id = sprint.completion_plan.get(
                "target_sprint_id"
            )
            destination = None
            if target_sprint_id:
                destination = Sprint.objects.filter(
                    pk=target_sprint_id,
                    workspace_id=sprint.workspace_id,
                    project_id=sprint.project_id,
                ).values(
                    "id", "name", "status", "capacity_points",
                    "start_date", "end_date",
                ).first()

            return Response({
                "sprint": SprintSerializer(sprint).data,
                "pending": True,
                "plan": sprint.completion_plan,
                "issues": issues,
                "open_issues": [
                    issue for issue in issues
                    if issue["status"] != "done"
                ],
                "metrics": metrics,
                "destination": destination,
            })

        issues = get_sprint_issues(sprint)
        metrics = calculate_metrics(issues)
        metrics["velocity_percent"] = (
            round(
                100 * metrics["completed_points"]
                / sprint.committed_points,
                1,
            )
            if sprint.committed_points
            else 0
        )

        open_issues = [
            issue for issue in issues
            if issue["status"] != "done"
        ]

        destinations = list(
            Sprint.objects.filter(
                workspace_id=sprint.workspace_id,
                project_id=sprint.project_id,
                status__in=[
                    Sprint.Status.PLANNED,
                    Sprint.Status.ACTIVE,
                ],
            ).exclude(
                pk=sprint.id
            ).values(
                "id", "name", "status",
                "capacity_points", "start_date",
                "end_date",
            )
        )

        return Response({
            "sprint": SprintSerializer(sprint).data,
            "issues": issues,
            "open_issues": open_issues,
            "metrics": metrics,
            "destinations": destinations,
        })

    def post(self, request, sprint_id):
        sprint, _ = scoped_sprint(
            request,
            sprint_id,
            manage=True,
        )

        if sprint.status == Sprint.Status.COMPLETED:
            return Response({
                "sprint": SprintSerializer(sprint).data,
                "snapshot": sprint.completion_snapshot,
            })

        recipients = workspace_member_ids(request, sprint.workspace_id)

        if sprint.status == Sprint.Status.ACTIVE:
            serializer = CompleteSprintSerializer(
                data=request.data
            )
            serializer.is_valid(raise_exception=True)
            values = serializer.validated_data

            with transaction.atomic():
                sprint = (
                    Sprint.objects
                    .select_for_update()
                    .get(pk=sprint_id)
                )

                if sprint.status == Sprint.Status.ACTIVE:
                    mode = values["mode"]
                    target = None

                    if mode == "next":
                        target = get_object_or_404(
                            Sprint.objects.select_for_update(),
                            pk=values["target_sprint_id"],
                            workspace_id=sprint.workspace_id,
                            project_id=sprint.project_id,
                            status__in=[
                                Sprint.Status.PLANNED,
                                Sprint.Status.ACTIVE,
                            ],
                        )

                        if target.pk == sprint.pk:
                            raise ValidationError(
                                "Cannot roll over to the same sprint."
                            )

                    elif mode == "new":
                        target = create_sprint(
                            sprint.workspace_id,
                            sprint.project_id,
                            request.user.id,
                            {
                                "name": values.get(
                                    "new_name",
                                    f"Sprint {sprint.number + 1}",
                                ),
                                "goal": "",
                                "start_date": values[
                                    "new_start_date"
                                ],
                                "end_date": values[
                                    "new_end_date"
                                ],
                                "capacity_points": values[
                                    "new_capacity_points"
                                ],
                            },
                        )

                    selected = values.get("selected_issue_ids")

                    sprint.status = Sprint.Status.COMPLETING
                    sprint.completion_operation_id = uuid.uuid4()

                    sprint.completion_plan = {
                        "mode": mode,
                        "target_sprint_id": (
                            str(target.id) if target else None
                        ),
                        "selected_issue_ids": (
                            [str(item) for item in selected]
                            if selected is not None
                            else None
                        ),
                    }

                    sprint.save(
                        update_fields=[
                            "status",
                            "completion_operation_id",
                            "completion_plan",
                            "updated_at",
                        ]
                    )

        # Only persisted completion data is used from here.
        # Repeated requests reuse the same operation ID.
        sprint.refresh_from_db()

        if sprint.status == Sprint.Status.COMPLETED:
            return Response({
                "sprint": SprintSerializer(sprint).data,
                "snapshot": sprint.completion_snapshot,
            })

        if sprint.status != Sprint.Status.COMPLETING:
            raise ValidationError(
                "Sprint must be active before completion."
            )

        # Cross-service call is outside the local transaction.
        # The Issue service owns an idempotent atomic rollover.
        result = rollover_issues(sprint)
        metrics = result["metrics"]
        metrics["velocity_percent"] = (
            round(
                100 * metrics["completed_points"]
                / sprint.committed_points,
                1,
            )
            if sprint.committed_points
            else 0
        )

        moved_ids = set(result["moved_issue_ids"])
        moved = [
            issue
            for issue in result["issues"]
            if issue["id"] in moved_ids
        ]

        with transaction.atomic():
            sprint = (
                Sprint.objects
                .select_for_update()
                .get(pk=sprint_id)
            )

            if sprint.status != Sprint.Status.COMPLETED:
                sprint.status = Sprint.Status.COMPLETED
                sprint.completed_at = timezone.now()

                sprint.completed_points = metrics[
                    "completed_points"
                ]
                sprint.completed_issues = metrics[
                    "completed_issues"
                ]

                sprint.carryover_issues = len(moved)
                sprint.carryover_points = sum(
                    int(issue.get("story_points") or 0)
                    for issue in moved
                )

                sprint.completion_snapshot = result

                sprint.save(
                    update_fields=[
                        "status",
                        "completed_at",
                        "completed_points",
                        "completed_issues",
                        "carryover_points",
                        "carryover_issues",
                        "completion_snapshot",
                        "updated_at",
                    ]
                )

                store_snapshot(
                    sprint,
                    issues=result["issues"],
                )
                SprintEvent.objects.create(
                    event_type="sprint.completed",
                    payload={
                        "workspace_id": str(sprint.workspace_id),
                        "project_id": str(sprint.project_id),
                        "sprint_id": str(sprint.id),
                        "actor_id": str(request.user.id),
                        "recipient_ids": recipients,
                        "message": f"Sprint {sprint.name} completed.",
                    },
                )

        return Response({
            "sprint": SprintSerializer(sprint).data,
            "snapshot": sprint.completion_snapshot,
        })


class SprintRetrospective(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, sprint_id):
        sprint, role = scoped_sprint(request, sprint_id)

        participation = SprintParticipation.objects.filter(
            sprint=sprint
        )

        attended = participation.filter(attended=True)

        sentiment = attended.filter(
            sentiment__isnull=False
        ).aggregate(
            average=Avg("sentiment")
        )["average"]

        return Response({
            "sprint": SprintSerializer(sprint).data,
            "can_manage": role in ("owner", "admin"),
            "notes": serialized_notes(
                sprint,
                request.user.id,
            ),
            "attendance": ParticipationSerializer(
                participation,
                many=True,
            ).data,
            "attendance_count": attended.count(),
            "average_sentiment": (
                round(sentiment, 1)
                if sentiment is not None
                else None
            ),
            "ai_themes": sprint.ai_themes,
            "action_items": sprint.notes.filter(
                category=RetrospectiveNote.Category.ACTION
            ).count(),
        })


class SprintVotingPhase(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, sprint_id):
        scoped_sprint(
            request,
            sprint_id,
            manage=True,
        )

        with transaction.atomic():
            sprint = (
                Sprint.objects
                .select_for_update()
                .get(pk=sprint_id)
            )
            transitions = {
                Sprint.RetrospectivePhase.COLLECTING:
                    Sprint.RetrospectivePhase.VOTING,
                Sprint.RetrospectivePhase.VOTING:
                    Sprint.RetrospectivePhase.CLOSED,
            }
            next_phase = transitions.get(
                sprint.retrospective_phase
            )

            if next_phase is None:
                raise ValidationError(
                    "Voting is already closed."
                )

            sprint.retrospective_phase = next_phase
            sprint.save(
                update_fields=[
                    "retrospective_phase",
                    "updated_at",
                ]
            )

        return Response(SprintSerializer(sprint).data)


class NoteCollection(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, sprint_id):
        sprint, _ = scoped_sprint(
            request,
            sprint_id,
            write=True,
        )

        serializer = RetrospectiveNoteWriteSerializer(
            data=request.data
        )
        serializer.is_valid(raise_exception=True)

        values = serializer.validated_data

        validate_assignee(
            request,
            sprint.workspace_id,
            values.get("assignee_id"),
        )

        note = RetrospectiveNote.objects.create(
            sprint=sprint,
            author_id=request.user.id,
            **values,
        )

        return Response(
            RetrospectiveNoteSerializer(
                note,
                context={"user_id": request.user.id},
            ).data,
            status=201,
        )


class NoteDetail(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, sprint_id, note_id):
        sprint, role = scoped_sprint(
            request,
            sprint_id,
            write=True,
        )

        note = get_note(sprint, note_id)

        if (
            note.author_id != request.user.id
            and role not in ("owner", "admin")
        ):
            raise PermissionDenied(
                "You cannot edit this feedback."
            )

        serializer = RetrospectiveNoteWriteSerializer(
            instance=note,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)

        values = serializer.validated_data

        validate_assignee(
            request,
            sprint.workspace_id,
            values.get("assignee_id"),
        )

        for field, value in values.items():
            setattr(note, field, value)

        note.save()

        return Response(
            RetrospectiveNoteSerializer(
                note,
                context={"user_id": request.user.id},
            ).data
        )

    def delete(self, request, sprint_id, note_id):
        sprint, role = scoped_sprint(
            request,
            sprint_id,
            write=True,
        )

        note = get_note(sprint, note_id)

        if (
            note.author_id != request.user.id
            and role not in ("owner", "admin")
        ):
            raise PermissionDenied(
                "You cannot delete this feedback."
            )

        note.delete()

        return Response(status=204)


class NoteVote(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, sprint_id, note_id):
        sprint, _ = scoped_sprint(
            request,
            sprint_id,
            write=True,
        )

        if (
            sprint.retrospective_phase
            != Sprint.RetrospectivePhase.VOTING
        ):
            raise ValidationError("Voting is not open.")

        note = get_note(sprint, note_id)

        RetrospectiveVote.objects.get_or_create(
            note=note,
            user_id=request.user.id,
        )

        return Response({"voted": True})

    def delete(self, request, sprint_id, note_id):
        sprint, _ = scoped_sprint(
            request,
            sprint_id,
            write=True,
        )

        if (
            sprint.retrospective_phase
            != Sprint.RetrospectivePhase.VOTING
        ):
            raise ValidationError("Voting is not open.")

        note = get_note(sprint, note_id)

        RetrospectiveVote.objects.filter(
            note=note,
            user_id=request.user.id,
        ).delete()

        return Response({"voted": False})


class NoteComments(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, sprint_id, note_id):
        sprint, _ = scoped_sprint(
            request,
            sprint_id,
            write=True,
        )

        note = get_note(sprint, note_id)

        serializer = CommentWriteSerializer(
            data=request.data
        )
        serializer.is_valid(raise_exception=True)

        comment = RetrospectiveComment.objects.create(
            note=note,
            author_id=request.user.id,
            **serializer.validated_data,
        )

        return Response(
            RetrospectiveCommentSerializer(comment).data,
            status=201,
        )


class SprintCheckIn(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, sprint_id):
        sprint, _ = scoped_sprint(
            request,
            sprint_id,
            write=True,
        )

        serializer = ParticipationWriteSerializer(
            data=request.data
        )
        serializer.is_valid(raise_exception=True)

        participant, _ = (
            SprintParticipation.objects.update_or_create(
                sprint=sprint,
                user_id=request.user.id,
                defaults=serializer.validated_data,
            )
        )

        return Response(
            ParticipationSerializer(participant).data
        )


class SprintBurndown(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, sprint_id):
        sprint, _ = scoped_sprint(request, sprint_id)

        snapshots = sprint.burndown.order_by("date")

        return Response({
            "sprint": SprintSerializer(sprint).data,
            "snapshots": BurndownSerializer(
                snapshots,
                many=True,
            ).data,
        })

    def post(self, request, sprint_id):
        sprint, _ = scoped_sprint(
            request,
            sprint_id,
            manage=True,
        )

        if sprint.status != Sprint.Status.ACTIVE:
            raise ValidationError(
                "Only active sprints can record live burndown."
            )

        snapshot = store_snapshot(sprint)

        return Response(
            BurndownSerializer(snapshot).data
        )


class SprintThemes(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, sprint_id):
        sprint, _ = scoped_sprint(
            request,
            sprint_id,
            manage=True,
        )

        themes = extract_ai_themes(sprint)

        return Response({"themes": themes})


class SprintReport(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, sprint_id):
        sprint, _ = scoped_sprint(request, sprint_id)

        report_format = request.query_params.get(
            "format",
            "md",
        )

        safe_name = f"sprint-{sprint.number}-retrospective"

        if report_format == "data":
            report_data = build_burndown_report_data(sprint)
            report_data["sprint"] = SprintSerializer(sprint).data
            report_data["snapshots"] = BurndownSerializer(
                sprint.burndown.order_by("date"),
                many=True,
            ).data
            return Response(report_data)

        if report_format == "burndown-csv":
            report_data = build_burndown_report_data(sprint)
            response = HttpResponse(
                build_burndown_csv(sprint, report_data),
                content_type="text/csv; charset=utf-8",
            )
            response["Content-Disposition"] = (
                f'attachment; filename="sprint-{sprint.number}-burndown-history.csv"'
            )
            response["Cache-Control"] = "private, no-store"
            return response

        if report_format == "burndown-pdf":
            report_data = build_burndown_report_data(sprint)
            response = HttpResponse(
                build_burndown_pdf(sprint, report_data),
                content_type="application/pdf",
            )
            response["Content-Disposition"] = (
                f'attachment; filename="sprint-{sprint.number}-burndown-report.pdf"'
            )
            response["Cache-Control"] = "private, no-store"
            return response

        if report_format == "md":
            response = HttpResponse(
                build_report_markdown(sprint),
                content_type="text/markdown; charset=utf-8",
            )

            response["Content-Disposition"] = (
                f'attachment; filename="{safe_name}.md"'
            )

        elif report_format == "pdf":
            response = HttpResponse(
                build_report_pdf(sprint),
                content_type="application/pdf",
            )

            response["Content-Disposition"] = (
                f'attachment; filename="{safe_name}.pdf"'
            )

        else:
            raise ValidationError({
                "format": "Use md, pdf, data, burndown-csv, or burndown-pdf."
            })

        response["Cache-Control"] = "private, no-store"

        return response


class SprintReportJobCollection(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, sprint_id):
        sprint, _ = scoped_sprint(request, sprint_id)
        report_format = request.data.get("format", "burndown-pdf")
        if report_format not in SprintReportJob.Format.values:
            raise ValidationError({"format": "Choose a supported sprint report format."})
        with transaction.atomic():
            job = SprintReportJob.objects.create(
                sprint=sprint,
                workspace_id=sprint.workspace_id,
                project_id=sprint.project_id,
                requested_by=request.user.id,
                report_format=report_format,
            )
            from .tasks import generate_report_job

            transaction.on_commit(lambda: generate_report_job.delay(str(job.id)))
        return Response(self.serialize(job), status=status.HTTP_202_ACCEPTED)

    @staticmethod
    def serialize(job):
        return {
            "id": str(job.id),
            "sprint_id": str(job.sprint_id),
            "format": job.report_format,
            "status": job.status,
            "attempts": job.attempts,
            "error": job.error,
            "created_at": job.created_at,
            "completed_at": job.completed_at,
            "download_url": (
                f"/api/sprint/sprints/{job.sprint_id}/report-jobs/{job.id}/download"
                if job.status == SprintReportJob.Status.COMPLETED
                else None
            ),
        }


class SprintReportJobDetail(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, sprint_id, job_id):
        sprint, _ = scoped_sprint(request, sprint_id)
        job = get_object_or_404(
            SprintReportJob,
            pk=job_id,
            sprint=sprint,
            workspace_id=sprint.workspace_id,
            project_id=sprint.project_id,
        )
        return Response(SprintReportJobCollection.serialize(job))


class SprintReportJobRetry(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, sprint_id, job_id):
        sprint, _ = scoped_sprint(request, sprint_id, write=True)
        with transaction.atomic():
            job = get_object_or_404(
                SprintReportJob.objects.select_for_update(),
                pk=job_id,
                sprint=sprint,
                workspace_id=sprint.workspace_id,
                project_id=sprint.project_id,
            )
            if job.status != SprintReportJob.Status.FAILED:
                raise ValidationError("Only failed report jobs can be retried.")
            job.status = SprintReportJob.Status.PENDING
            job.error = ""
            job.attempts = 0
            job.completed_at = None
            job.content = None
            job.save(
                update_fields=[
                    "status",
                    "error",
                    "attempts",
                    "completed_at",
                    "content",
                    "updated_at",
                ]
            )
            from .tasks import generate_report_job

            transaction.on_commit(lambda: generate_report_job.delay(str(job.id)))
        return Response(SprintReportJobCollection.serialize(job), status=202)


class SprintReportJobDownload(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, sprint_id, job_id):
        sprint, _ = scoped_sprint(request, sprint_id)
        job = get_object_or_404(
            SprintReportJob,
            pk=job_id,
            sprint=sprint,
            workspace_id=sprint.workspace_id,
            project_id=sprint.project_id,
            status=SprintReportJob.Status.COMPLETED,
        )
        response = HttpResponse(
            bytes(job.content or b""),
            content_type=job.content_type,
        )
        response["Content-Disposition"] = f'attachment; filename="{job.filename}"'
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response
