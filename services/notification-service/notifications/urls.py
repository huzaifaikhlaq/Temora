from django.urls import path
from . import views

urlpatterns = [
    path("health/", views.Health.as_view()),
    path("workspaces/<uuid:workspace_id>/notifications/", views.NotificationCollection.as_view()),
    path("workspaces/<uuid:workspace_id>/notifications/unread-count/", views.UnreadNotificationCount.as_view()),
    path("workspaces/<uuid:workspace_id>/notifications/read-all/", views.ReadAllNotifications.as_view()),
    path("workspaces/<uuid:workspace_id>/notifications/<uuid:notification_id>/read/", views.NotificationRead.as_view()),
]
