from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.schema import with_errors
from apps.listings.models import Category
from apps.points.models import Point

from . import stock as stock_service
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


# --- Склад: остатки, выдача, списание, история, отчёт --------------------------

TAG = "Работа пункта"


def _team_point(user, point_id, *, manage=False) -> Point:
    """Пункт, с которым пользователь работает: команда пункта (или организатор) либо администратор."""
    point = Point.objects.filter(pk=point_id, is_active=True).first()
    if point is None:
        raise NotFound("Пункт не найден")
    perm = "points.manage_team" if manage else "points.accept_intake"
    if not (user.is_staff or user.has_perm(perm, point)):
        who = "организатор этого пункта" if manage else "команда этого пункта"
        raise PermissionDenied(f"Доступно только: {who} и администратор")
    return point


class StockItemSerializer(serializers.Serializer):
    category_id = serializers.IntegerField()
    category = serializers.CharField()
    category_name = serializers.CharField()
    items_in = serializers.IntegerField()
    items_issued = serializers.IntegerField()
    items_written_off = serializers.IntegerField()
    items_left = serializers.IntegerField()
    weight_left_kg = serializers.DecimalField(max_digits=12, decimal_places=3)


class OperationSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["intake", "issue", "writeoff"])
    id = serializers.IntegerField()
    created_at = serializers.DateTimeField()
    user_id = serializers.IntegerField(allow_null=True)
    user_name = serializers.CharField()
    staff_name = serializers.CharField()
    items_count = serializers.IntegerField()
    weight_kg = serializers.DecimalField(max_digits=12, decimal_places=3)
    points = serializers.IntegerField(help_text="«+» начислено при приёме, «−» списано при выдаче")
    description = serializers.CharField()


class StockItemInputSerializer(serializers.Serializer):
    category_id = serializers.PrimaryKeyRelatedField(source="category", queryset=Category.objects.all())
    weight_kg = serializers.DecimalField(
        max_digits=8, decimal_places=3, min_value=Decimal("0.001"), max_value=Decimal("1000"), required=False
    )


class IssueCreateSerializer(serializers.Serializer):
    user_id = serializers.IntegerField(min_value=1, help_text="ID участника, который забирает вещи")
    items = StockItemInputSerializer(many=True, allow_empty=False, max_length=100)
    points_cost = serializers.IntegerField(
        min_value=0, max_value=100000, default=0, help_text="Сколько эко-баллов списать (0 — бесплатно)"
    )


class IssueResultSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    points_spent = serializers.IntegerField()


class WriteOffCreateSerializer(serializers.Serializer):
    items = StockItemInputSerializer(many=True, allow_empty=False, max_length=100)
    reason = serializers.CharField(max_length=300)


class WriteOffResultSerializer(serializers.Serializer):
    id = serializers.IntegerField()


class ReportSerializer(serializers.Serializer):
    date_from = serializers.DateField()
    date_to = serializers.DateField()
    intakes = serializers.IntegerField()
    intake_items = serializers.IntegerField()
    intake_kg = serializers.DecimalField(max_digits=12, decimal_places=3)
    points_awarded = serializers.IntegerField()
    issues = serializers.IntegerField()
    issued_items = serializers.IntegerField()
    points_spent = serializers.IntegerField()
    writeoffs = serializers.IntegerField()
    shifts = serializers.IntegerField()
    shift_signups = serializers.IntegerField()
    check_ins = serializers.IntegerField()
    eco_mass_kg = serializers.DecimalField(max_digits=14, decimal_places=3)
    eco_co2_kg = serializers.DecimalField(max_digits=14, decimal_places=3)
    eco_water_l = serializers.DecimalField(max_digits=16, decimal_places=3)


class ReportQuerySerializer(serializers.Serializer):
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)

    def validate(self, attrs):
        today = timezone.localdate()
        attrs.setdefault("date_to", today)
        attrs.setdefault("date_from", attrs["date_to"] - timedelta(days=29))
        if attrs["date_from"] > attrs["date_to"]:
            raise serializers.ValidationError("Начало периода позже конца")
        return attrs


class StockView(APIView):
    @extend_schema(
        operation_id="getPointsPointidStock",
        tags=[TAG],
        summary="Остатки на складе пункта",
        description="По категориям верхнего уровня. Вещи на переработку на склад не попадают.",
        responses=with_errors({200: StockItemSerializer(many=True)}, 401, 403, 404),
    )
    def get(self, request, pointId):
        point = _team_point(request.user, pointId)
        return Response(StockItemSerializer(stock_service.stock(point), many=True).data)


class OperationsView(APIView):
    @extend_schema(
        operation_id="getPointsPointidOperations",
        tags=[TAG],
        summary="История операций склада",
        description="Последние 100 операций: приём, выдача, списание. Сначала новые.",
        responses=with_errors({200: OperationSerializer(many=True)}, 401, 403, 404),
    )
    def get(self, request, pointId):
        point = _team_point(request.user, pointId)
        return Response(OperationSerializer(stock_service.operations(point), many=True).data)


class IssueCreateView(APIView):
    @extend_schema(
        operation_id="postPointsPointidIssues",
        tags=[TAG],
        summary="Выдать вещи участнику",
        description="Команда пункта. Вещи списываются со склада, баллы — у участника (если points_cost > 0).",
        request=IssueCreateSerializer,
        responses=with_errors({201: IssueResultSerializer}, 400, 401, 403, 404, 409),
    )
    def post(self, request, pointId):
        point = _team_point(request.user, pointId)
        serializer = IssueCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        member = get_user_model().objects.filter(pk=data["user_id"], is_active=True).first()
        if member is None:
            raise ValidationError({"user_id": ["Участник с таким ID не найден"]})
        if member.pk == request.user.pk:
            raise ValidationError({"user_id": ["Нельзя оформить выдачу себе"]})
        issue = stock_service.create_issue(point, member, request.user, data["items"], data["points_cost"])
        return Response({"id": issue.pk, "points_spent": issue.points_spent}, status=status.HTTP_201_CREATED)


class WriteOffCreateView(APIView):
    @extend_schema(
        operation_id="postPointsPointidWriteoffs",
        tags=[TAG],
        summary="Списать вещи со склада",
        description="Организатор пункта или администратор.",
        request=WriteOffCreateSerializer,
        responses=with_errors({201: WriteOffResultSerializer}, 400, 401, 403, 404, 409),
    )
    def post(self, request, pointId):
        point = _team_point(request.user, pointId, manage=True)
        serializer = WriteOffCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        writeoff = stock_service.create_writeoff(point, request.user, data["items"], data["reason"].strip())
        return Response({"id": writeoff.pk}, status=status.HTTP_201_CREATED)


class ReportView(APIView):
    @extend_schema(
        operation_id="getPointsPointidReport",
        tags=[TAG],
        summary="Отчёт пункта за период",
        description="Организатор пункта или администратор. По умолчанию — последние 30 дней.",
        parameters=[
            OpenApiParameter("date_from", str, description="С какой даты (ГГГГ-ММ-ДД)"),
            OpenApiParameter("date_to", str, description="По какую дату включительно (ГГГГ-ММ-ДД)"),
        ],
        responses=with_errors({200: ReportSerializer}, 400, 401, 403, 404),
    )
    def get(self, request, pointId):
        point = _team_point(request.user, pointId, manage=True)
        query = ReportQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        data = stock_service.report(point, query.validated_data["date_from"], query.validated_data["date_to"])
        return Response(ReportSerializer(data).data)
