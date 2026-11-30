from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Notification
from .permissions import require_workspace_access
from .serializers import NotificationSerializer


class Health(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"status": "ok"})


class NotificationCollection(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        require_workspace_access(request, workspace_id)
        notifications = Notification.objects.filter(workspace_id=workspace_id, recipient_id=request.user.id)
        unread_count = notifications.filter(is_read=False).count()
        try:
            page = max(1, int(request.query_params.get("page", "1")))
        except ValueError:
            page = 1
        page_size = 30
        count = notifications.count()
        results = notifications[(page - 1) * page_size:page * page_size]
        return Response({
            "count": count,
            "unread_count": unread_count,
            "page": page,
            "has_next": page * page_size < count,
            "results": NotificationSerializer(results, many=True).data,
        })


class UnreadNotificationCount(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        require_workspace_access(request, workspace_id)
        count = Notification.objects.filter(workspace_id=workspace_id, recipient_id=request.user.id, is_read=False).count()
        return Response({"unread_count": count})


class NotificationRead(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, workspace_id, notification_id):
        require_workspace_access(request, workspace_id)
        notification = get_object_or_404(
            Notification,
            id=notification_id,
            workspace_id=workspace_id,
            recipient_id=request.user.id,
        )
        if not notification.is_read:
            notification.is_read = True
            notification.save(update_fields=["is_read"])
        return Response(NotificationSerializer(notification).data)


class ReadAllNotifications(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id):
        require_workspace_access(request, workspace_id)
        updated = Notification.objects.filter(
            workspace_id=workspace_id,
            recipient_id=request.user.id,
            is_read=False,
        ).update(is_read=True)
        return Response({"updated": updated}, status=status.HTTP_200_OK)
