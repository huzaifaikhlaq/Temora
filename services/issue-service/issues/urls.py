
from django.urls import path
from . import views
from .sprint_internal import (
    InternalSprintIssues,
    InternalSprintComplete,
)

from .comment_views import (
    IssueComments,
    IssueCommentDetail,
)
from .workflow_views import ProjectWorkflow, WorkflowStatusCollection, WorkflowStatusDetail

base = "workspaces/<uuid:workspace_id>/projects/<uuid:project_id>/issues/"

urlpatterns = [
    path("health/", views.Health.as_view()),
    path("workspaces/<uuid:workspace_id>/projects/<uuid:project_id>/workflow/", ProjectWorkflow.as_view()),
    path("workspaces/<uuid:workspace_id>/projects/<uuid:project_id>/workflow/statuses/", WorkflowStatusCollection.as_view()),
    path("workspaces/<uuid:workspace_id>/projects/<uuid:project_id>/workflow/statuses/<uuid:status_id>/", WorkflowStatusDetail.as_view()),

    path(
        base,
        views.IssueCollection.as_view(),
    ),
    path(
        base + "<uuid:issue_id>/",
        views.IssueDetail.as_view(),
    ),
    path(
        base + "<uuid:issue_id>/attachments/",
        views.IssueAttachments.as_view(),
    ),
    path(
        base + "<uuid:issue_id>/attachments/<uuid:attachment_id>/",
        views.IssueAttachmentDetail.as_view(),
    ),
     path(
        "internal/sprints/<uuid:sprint_id>/issues/",
        InternalSprintIssues.as_view(),
    ),
    path(
        "internal/sprints/<uuid:sprint_id>/complete/",
        InternalSprintComplete.as_view(),
    ),
    path(
        base + "<uuid:issue_id>/comments/",
        IssueComments.as_view(),
    ),

    path(
        base + (
            "<uuid:issue_id>/comments/"
            "<uuid:comment_id>/"
        ),
         IssueCommentDetail.as_view(),
    ),
]
