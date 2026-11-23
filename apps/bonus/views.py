from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.schema import with_errors

from .models import PointsEntry
from .services import get_balance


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
