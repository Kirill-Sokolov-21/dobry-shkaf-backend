"""Заявки на роль: участник просит стать волонтёром или организатором пункта, администратор решает.

При одобрении участник сразу попадает в команду пункта (права выдаёт apps/roles/signals.py).
"""
from django.db import IntegrityError, transaction
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import Conflict
from apps.core.schema import with_errors
from apps.notifications.models import Notification
from apps.notifications.services import notify
from apps.points.models import Point

from .models import PointMembership, RoleRequest

TAG = "Работа пункта"


class RoleRequestSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(read_only=True)
    user_name = serializers.CharField(source="user.first_name", read_only=True)
    point_id = serializers.IntegerField(read_only=True)
    point_name = serializers.CharField(source="point.name", read_only=True)

    class Meta:
        model = RoleRequest
        fields = [
            "id",
            "user_id",
            "user_name",
            "point_id",
            "point_name",
            "role",
            "message",
            "status",
            "comment",
            "created_at",
            "decided_at",
        ]
        read_only_fields = fields


class RoleRequestCreateSerializer(serializers.Serializer):
    point_id = serializers.IntegerField()
    role = serializers.ChoiceField(choices=PointMembership.Role.choices)
    message = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")


class RoleRequestDecisionSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=["approve", "reject"])
    comment = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")


def _requests():
    return RoleRequest.objects.select_related("user", "point")


class MyRoleRequestsView(APIView):
    @extend_schema(
        operation_id="getMeRoleRequests",
        tags=[TAG],
        summary="Мои заявки на роль",
        responses=with_errors({200: RoleRequestSerializer(many=True)}, 401),
    )
    def get(self, request):
        return Response(RoleRequestSerializer(_requests().filter(user=request.user), many=True).data)

    @extend_schema(
        operation_id="postMeRoleRequests",
        tags=[TAG],
        summary="Подать заявку на роль",
        description=(
            "Стать волонтёром или организатором пункта. Пока заявка в тот же пункт не рассмотрена, новую подать нельзя (409)."
        ),
        request=RoleRequestCreateSerializer,
        responses=with_errors({201: RoleRequestSerializer}, 400, 401, 404, 409),
    )
    def post(self, request):
        serializer = RoleRequestCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        point = Point.objects.filter(pk=data["point_id"], is_active=True).first()
        if point is None:
            raise NotFound("Пункт не найден")

        current = PointMembership.objects.filter(user=request.user, point=point).first()
        if current and (current.role == data["role"] or current.role == PointMembership.Role.ORGANIZER):
            raise Conflict(f"Вы уже {current.get_role_display()} в этом пункте")
        try:
            with transaction.atomic():
                role_request = RoleRequest.objects.create(
                    user=request.user, point=point, role=data["role"], message=data["message"].strip()
                )
        except IntegrityError:
            raise Conflict("Заявка в этот пункт уже на рассмотрении") from None
        return Response(RoleRequestSerializer(role_request).data, status=status.HTTP_201_CREATED)


class AdminRoleRequestListView(GenericAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = RoleRequestSerializer

    @extend_schema(
        operation_id="getAdminRoleRequests",
        tags=["Администратор"],
        summary="Заявки на роль",
        parameters=[
            OpenApiParameter("status", str, description="pending, approved или rejected (по умолчанию pending)"),
            OpenApiParameter("page", int, description="Номер страницы"),
            OpenApiParameter("page_size", int, description="Записей на странице (до 100)"),
        ],
        responses=with_errors({200: RoleRequestSerializer(many=True)}, 401, 403),
    )
    def get(self, request):
        wanted = request.query_params.get("status", RoleRequest.Status.PENDING)
        if wanted not in RoleRequest.Status.values:
            wanted = RoleRequest.Status.PENDING
        page = self.paginate_queryset(_requests().filter(status=wanted))
        return self.get_paginated_response(RoleRequestSerializer(page, many=True).data)


class AdminRoleRequestDecisionView(APIView):
    permission_classes = [IsAdminUser]

    @extend_schema(
        operation_id="postAdminRoleRequestsRequestidDecision",
        tags=["Администратор"],
        summary="Одобрить или отклонить заявку на роль",
        description="approve — участник сразу попадает в команду пункта с запрошенной ролью.",
        request=RoleRequestDecisionSerializer,
        responses=with_errors({200: RoleRequestSerializer}, 400, 401, 403, 404, 409),
    )
    def post(self, request, requestId):
        serializer = RoleRequestDecisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        with transaction.atomic():
            role_request = _requests().select_for_update(of=("self",)).filter(pk=requestId).first()
            if role_request is None:
                raise NotFound("Заявка не найдена")
            if role_request.status != RoleRequest.Status.PENDING:
                raise Conflict("Заявка уже рассмотрена")

            approve = data["decision"] == "approve"
            if approve:
                membership, created = PointMembership.objects.get_or_create(
                    user=role_request.user, point=role_request.point, defaults={"role": role_request.role}
                )
                if not created and membership.role != role_request.role:
                    membership.role = role_request.role
                    membership.save()

            role_request.status = RoleRequest.Status.APPROVED if approve else RoleRequest.Status.REJECTED
            role_request.comment = data["comment"].strip()
            role_request.decided_by = request.user
            role_request.decided_at = timezone.now()
            role_request.save()

            role = role_request.get_role_display()
            verdict = "одобрена" if approve else "отклонена"
            text = f"Заявка «{role} в пункте {role_request.point.name}» {verdict}"
            notify(role_request.user, Notification.Kind.ROLE, f"{text}: {role_request.comment}" if role_request.comment else text)

        return Response(RoleRequestSerializer(role_request).data)
