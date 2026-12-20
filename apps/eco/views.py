from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.schema import with_errors

from .achievements import check_achievements
from .models import EcoEvent
from .services import user_stats


class EcoHistorySerializer(serializers.ModelSerializer):
    class Meta:
        model = EcoEvent
        fields = ["kind", "mass_kg", "co2_kg", "water_l", "created_at"]
        read_only_fields = fields


class EcoStatsSerializer(serializers.Serializer):
    textile_kg = serializers.DecimalField(max_digits=14, decimal_places=3, help_text="Спасено текстиля, кг")
    co2_kg = serializers.DecimalField(max_digits=14, decimal_places=3, help_text="Меньше выбросов CO₂, кг")
    water_l = serializers.DecimalField(max_digits=16, decimal_places=3, help_text="Сэкономлено воды, л")
    level = serializers.IntegerField(help_text="Уровень эко-хранителя: 1–4")
    reuse_kg = serializers.DecimalField(max_digits=14, decimal_places=3, help_text="Вторая жизнь, кг: по ней уровень")
    level_from_kg = serializers.FloatField(help_text="С какой массы начался текущий уровень")
    next_level_kg = serializers.FloatField(allow_null=True, help_text="Масса для следующего уровня; null — максимум")
    history = EcoHistorySerializer(many=True, help_text="Последние 20 событий")


class AchievementSerializer(serializers.Serializer):
    code = serializers.CharField()
    title = serializers.CharField()
    description = serializers.CharField()
    goal = serializers.IntegerField()
    progress = serializers.IntegerField()
    earned_at = serializers.DateTimeField(allow_null=True, help_text="null — ещё не получено")


class MeEcoView(APIView):
    @extend_schema(
        operation_id="getMeEco",
        tags=["Профиль"],
        summary="Мой экотрекер",
        responses=with_errors({200: EcoStatsSerializer}, 401),
    )
    def get(self, request):
        return Response(EcoStatsSerializer(user_stats(request.user)).data)


class MeAchievementsView(APIView):
    @extend_schema(
        operation_id="getMeAchievements",
        tags=["Профиль"],
        summary="Мои достижения",
        description="Все значки с прогрессом. Выполненные условия засчитываются сразу при запросе.",
        responses=with_errors({200: AchievementSerializer(many=True)}, 401),
    )
    def get(self, request):
        return Response(AchievementSerializer(check_achievements(request.user), many=True).data)
