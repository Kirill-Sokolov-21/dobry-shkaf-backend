from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.schema import with_errors

from .services import user_stats


class EcoStatsSerializer(serializers.Serializer):
    textile_kg = serializers.DecimalField(max_digits=14, decimal_places=3, help_text="Спасено текстиля, кг")
    co2_kg = serializers.DecimalField(max_digits=14, decimal_places=3, help_text="Меньше выбросов CO₂, кг")
    water_l = serializers.DecimalField(max_digits=16, decimal_places=3, help_text="Сэкономлено воды, л")
    level = serializers.IntegerField(help_text="Уровень эко-хранителя: 1–4")


class MeEcoView(APIView):
    @extend_schema(
        operation_id="getMeEco",
        tags=["Профиль"],
        summary="Мой экотрекер",
        responses=with_errors({200: EcoStatsSerializer}, 401),
    )
    def get(self, request):
        return Response(EcoStatsSerializer(user_stats(request.user)).data)
