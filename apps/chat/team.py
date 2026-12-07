"""Чат команды пункта: волонтёры и организаторы пункта, плюс администраторы.

Новые сообщения рассылаются по WebSocket событием
    {"type": "team.message", "point_id": 4, "message": {TeamMessage}}
всем членам команды пункта.
"""
import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from apps.core.schema import with_errors
from apps.points.models import Point
from apps.roles.models import PointMembership

from .models import TeamMessage
from .realtime import user_group

logger = logging.getLogger(__name__)


class TeamMessageSerializer(serializers.ModelSerializer):
    sender_id = serializers.IntegerField(read_only=True)
    sender_name = serializers.CharField(source="sender.first_name", read_only=True)

    class Meta:
        model = TeamMessage
        fields = ["id", "sender_id", "sender_name", "text", "created_at"]
        read_only_fields = fields


class TeamMessageCreateSerializer(serializers.Serializer):
    text = serializers.CharField(max_length=4000)


def _team_point(user, point_id) -> Point:
    point = Point.objects.filter(pk=point_id, is_active=True).first()
    if point is None:
        raise NotFound("Пункт не найден")
    if not (user.is_staff or PointMembership.objects.filter(user=user, point=point).exists()):
        raise PermissionDenied("Чат команды доступен только команде пункта")
    return point


def _broadcast(message: TeamMessage) -> None:
    layer = get_channel_layer()
    payload = {
        "type": "team.message",
        "point_id": message.point_id,
        "message": TeamMessageSerializer(message).data,
    }
    recipients = set(PointMembership.objects.filter(point_id=message.point_id).values_list("user_id", flat=True))
    recipients.add(message.sender_id)
    for user_id in recipients:
        try:
            async_to_sync(layer.group_send)(user_group(user_id), {"type": "team.message", "payload": payload})
        except Exception:  # сообщение сохранено; клиент получит его при следующей загрузке
            logger.exception("Не удалось доставить сообщение команды %s пользователю %s", message.pk, user_id)


class TeamChatView(GenericAPIView):
    serializer_class = TeamMessageSerializer

    @extend_schema(
        operation_id="getPointsPointidTeamChat",
        tags=["Чат"],
        summary="Сообщения чата команды пункта",
        description="Сначала новые: страница 1 — последние сообщения.",
        parameters=[
            OpenApiParameter("page", int, description="Номер страницы"),
            OpenApiParameter("page_size", int, description="Записей на странице"),
        ],
        responses=with_errors({200: TeamMessageSerializer(many=True)}, 401, 403, 404),
    )
    def get(self, request, pointId):
        point = _team_point(request.user, pointId)
        page = self.paginate_queryset(point.team_messages.select_related("sender").order_by("-created_at", "-id"))
        return self.get_paginated_response(TeamMessageSerializer(page, many=True).data)

    @extend_schema(
        operation_id="postPointsPointidTeamChat",
        tags=["Чат"],
        summary="Написать в чат команды",
        request=TeamMessageCreateSerializer,
        responses=with_errors({201: TeamMessageSerializer}, 400, 401, 403, 404),
    )
    def post(self, request, pointId):
        point = _team_point(request.user, pointId)
        serializer = TeamMessageCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            message = TeamMessage.objects.create(point=point, sender=request.user, text=serializer.validated_data["text"])
            transaction.on_commit(lambda: _broadcast(message))
        return Response(TeamMessageSerializer(message).data, status=status.HTTP_201_CREATED)
