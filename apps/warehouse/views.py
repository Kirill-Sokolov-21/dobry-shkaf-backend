from decimal import Decimal

from django.contrib.auth import get_user_model
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.schema import with_errors
from apps.listings.models import Category
from apps.points.models import Point

from .services import create_intake


class IntakeItemSerializer(serializers.Serializer):
    category_id = serializers.PrimaryKeyRelatedField(source="category", queryset=Category.objects.all())
    weight_kg = serializers.DecimalField(
        max_digits=8, decimal_places=3, min_value=Decimal("0.001"), max_value=Decimal("1000")
    )
    for_recycling = serializers.BooleanField(
        required=False, default=False, help_text="Вещь на переработку: для экоэффекта считается только масса"
    )


class IntakeCreateSerializer(serializers.Serializer):
    user_id = serializers.IntegerField(
        min_value=1, help_text="ID участника, который сдаёт вещи (он называет его волонтёру)"
    )
    items = IntakeItemSerializer(many=True, allow_empty=False, max_length=200)


class IntakeResultSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    points_added = serializers.IntegerField()


class IntakeCreateView(APIView):
    @extend_schema(
        operation_id="postPointsPointidIntakes",
        tags=["Работа пункта"],
        summary="Принять вещи и начислить баллы",
        description="Только для волонтёров и организаторов этого пункта. Баллы считаются по весу и категории.",
        request=IntakeCreateSerializer,
        responses=with_errors({201: IntakeResultSerializer}, 400, 401, 403, 404),
    )
    def post(self, request, pointId):
        point = Point.objects.filter(pk=pointId, is_active=True).first()
        if point is None:
            raise NotFound("Пункт не найден")
        if not (request.user.is_staff or request.user.has_perm("points.accept_intake", point)):
            raise PermissionDenied("Принимать вещи могут только волонтёры и организаторы этого пункта")

        serializer = IntakeCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        member = get_user_model().objects.filter(pk=data["user_id"], is_active=True).first()
        if member is None:
            raise ValidationError({"user_id": ["Участник с таким ID не найден"]})
        if member.pk == request.user.pk:
            raise ValidationError({"user_id": ["Нельзя оформить приём вещей на себя"]})

        accepted = set(point.accepted_categories.values_list("pk", flat=True))
        if accepted:  # пустой список — пункт принимает всё; подкатегория проверяется по родителю
            rejected = [
                item["category"].name
                for item in data["items"]
                if (item["category"].parent_id or item["category"].pk) not in accepted
            ]
            if rejected:
                raise ValidationError({"items": [f"Пункт не принимает: {', '.join(sorted(set(rejected)))}"]})

        intake = create_intake(point, member, request.user, data["items"])
        return Response({"id": intake.pk, "points_added": intake.points_added}, status=status.HTTP_201_CREATED)
