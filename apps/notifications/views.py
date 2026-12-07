from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.schema import with_errors

from .models import Notification

LIMIT = 30


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ["id", "kind", "text", "is_read", "created_at"]
        read_only_fields = fields


class NotificationsInfoSerializer(serializers.Serializer):
    unread = serializers.IntegerField(help_text="Сколько непрочитанных")
    items = NotificationSerializer(many=True)


def _info(user):
    items = Notification.objects.filter(user=user)[:LIMIT]
    unread = Notification.objects.filter(user=user, is_read=False).count()
    return {"unread": unread, "items": NotificationSerializer(items, many=True).data}


class MyNotificationsView(APIView):
    @extend_schema(
        operation_id="getMeNotifications",
        tags=["Профиль"],
        summary="Мои уведомления",
        description="Последние 30 уведомлений и число непрочитанных.",
        responses=with_errors({200: NotificationsInfoSerializer}, 401),
    )
    def get(self, request):
        return Response(_info(request.user))


class ReadNotificationsView(APIView):
    @extend_schema(
        operation_id="postMeNotificationsRead",
        tags=["Профиль"],
        summary="Отметить все уведомления прочитанными",
        request=None,
        responses=with_errors({200: NotificationsInfoSerializer}, 401),
    )
    def post(self, request):
        Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
        return Response(_info(request.user))
