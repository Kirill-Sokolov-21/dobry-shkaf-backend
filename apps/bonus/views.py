import uuid

from django.contrib.auth import get_user_model
from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import Conflict
from apps.core.schema import with_errors
from apps.notifications.models import Notification
from apps.notifications.services import notify

from .models import PointsEntry
from .services import add_entry, get_balance


class PointsOperationSerializer(serializers.ModelSerializer):
    class Meta:
        model = PointsEntry
        fields = ["amount", "reason", "created_at"]


class PointsInfoSerializer(serializers.Serializer):
    balance = serializers.IntegerField()
    history = PointsOperationSerializer(many=True)


class MePointsView(APIView):
    @extend_schema(
        operation_id="getMePoints",
        tags=["Профиль"],
        summary="Баланс и история эко-баллов",
        responses=with_errors({200: PointsInfoSerializer}, 401),
    )
    def get(self, request):
        history = PointsEntry.objects.filter(user=request.user)
        return Response(
            {
                "balance": get_balance(request.user),
                "history": PointsOperationSerializer(history, many=True).data,
            }
        )


# --- Начисление баллов администратором ----------------------------------------


class AdminPointsGrantSerializer(serializers.Serializer):
    amount = serializers.IntegerField(help_text="Сколько баллов начислить; отрицательное число — списать")
    comment = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")

    def validate_amount(self, value):
        if value == 0:
            raise serializers.ValidationError("Укажите число баллов, отличное от нуля")
        if abs(value) > 100_000:
            raise serializers.ValidationError("Не больше 100 000 баллов за раз")
        return value


class AdminPointsGrantView(APIView):
    permission_classes = [IsAdminUser]

    @extend_schema(
        operation_id="postAdminUsersUseridPoints",
        tags=["Администратор"],
        summary="Начислить или списать эко-баллы",
        description="Ручная операция администратора. Баланс не может уйти в минус. Участник получает уведомление.",
        request=AdminPointsGrantSerializer,
        responses=with_errors({200: PointsInfoSerializer}, 400, 401, 403, 404, 409),
    )
    def post(self, request, userId):
        serializer = AdminPointsGrantSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        amount = serializer.validated_data["amount"]
        comment = serializer.validated_data["comment"].strip()

        with transaction.atomic():
            user = get_user_model().objects.select_for_update().filter(pk=userId).first()
            if user is None:
                raise NotFound("Пользователь не найден")
            if amount < 0 and get_balance(user) + amount < 0:
                raise Conflict("Нельзя списать больше, чем есть на балансе")
            add_entry(user, amount, PointsEntry.Reason.ADMIN, f"admin:{uuid.uuid4().hex}")
            verb = "начислил" if amount > 0 else "списал"
            text = f"Администратор {verb} {abs(amount)} эко-баллов"
            notify(user, Notification.Kind.POINTS, f"{text}: {comment}" if comment else text)

        history = PointsEntry.objects.filter(user=user)
        return Response(
            {"balance": get_balance(user), "history": PointsOperationSerializer(history, many=True).data}
        )
