"""Команда пункта: кто волонтёр и организатор.

* администратор управляет командой любого пункта и назначает организаторов;
* организатор пункта добавляет и убирает волонтёров своего пункта;
* права на приём вещей выдаются автоматически (apps/roles/signals.py).
"""
from django.contrib.auth import get_user_model
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.schema import with_errors
from apps.points.models import Point

from .models import PointMembership

TAG = "Работа пункта"


class TeamMemberSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(read_only=True)
    first_name = serializers.CharField(source="user.first_name", read_only=True)

    class Meta:
        model = PointMembership
        fields = ["user_id", "first_name", "role"]
        read_only_fields = fields


class TeamMemberCreateSerializer(serializers.Serializer):
    user_id = serializers.IntegerField(min_value=1, help_text="ID участника из его профиля")
    role = serializers.ChoiceField(choices=PointMembership.Role.choices)


def _managed_point(user, point_id) -> Point:
    point = Point.objects.filter(pk=point_id, is_active=True).first()
    if point is None:
        raise NotFound("Пункт не найден")
    if not (user.is_staff or user.has_perm("points.manage_team", point)):
        raise PermissionDenied("Управлять командой могут организатор этого пункта и администратор")
    return point


def _ensure_can_touch(user, role):
    if role == PointMembership.Role.ORGANIZER and not user.is_staff:
        raise PermissionDenied("Назначать и снимать организаторов может только администратор")


class TeamView(APIView):
    @extend_schema(
        operation_id="getPointsPointidTeam",
        tags=[TAG],
        summary="Команда пункта",
        responses=with_errors({200: TeamMemberSerializer(many=True)}, 401, 403, 404),
    )
    def get(self, request, pointId):
        point = _managed_point(request.user, pointId)
        team = point.team.select_related("user").order_by("role", "user__first_name")
        return Response(TeamMemberSerializer(team, many=True).data)

    @extend_schema(
        operation_id="postPointsPointidTeam",
        tags=[TAG],
        summary="Добавить в команду или сменить роль",
        description="Организатор пункта добавляет волонтёров, администратор — волонтёров и организаторов.",
        request=TeamMemberCreateSerializer,
        responses=with_errors({200: TeamMemberSerializer, 201: TeamMemberSerializer}, 400, 401, 403, 404),
    )
    def post(self, request, pointId):
        point = _managed_point(request.user, pointId)
        serializer = TeamMemberCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user_id, role = serializer.validated_data["user_id"], serializer.validated_data["role"]

        member = get_user_model().objects.filter(pk=user_id, is_active=True).first()
        if member is None:
            raise ValidationError({"user_id": ["Участник с таким ID не найден"]})
        _ensure_can_touch(request.user, role)
        existing = PointMembership.objects.filter(point=point, user=member).first()
        if existing is not None:
            _ensure_can_touch(request.user, existing.role)
            existing.role = role
            existing.save()
            return Response(TeamMemberSerializer(existing).data)
        membership = PointMembership.objects.create(point=point, user=member, role=role)
        return Response(TeamMemberSerializer(membership).data, status=status.HTTP_201_CREATED)


class TeamMemberView(APIView):
    @extend_schema(
        operation_id="deletePointsPointidTeamUserid",
        tags=[TAG],
        summary="Убрать из команды",
        responses=with_errors({204: None}, 401, 403, 404),
    )
    def delete(self, request, pointId, userId):
        point = _managed_point(request.user, pointId)
        membership = PointMembership.objects.filter(point=point, user_id=userId).first()
        if membership is None:
            raise NotFound("Этот участник не состоит в команде пункта")
        _ensure_can_touch(request.user, membership.role)
        membership.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
