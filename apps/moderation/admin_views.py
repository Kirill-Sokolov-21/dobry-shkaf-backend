"""Жалобы на объявления, аналитика платформы, состояние интеграций."""
import uuid
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import IntegrityError, connection, transaction
from django.db.models import Count, DecimalField, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import Conflict
from apps.core.schema import with_errors
from apps.eco.models import EcoEvent
from apps.exchanges.models import Exchange
from apps.listings.models import Listing
from apps.notifications.models import Notification
from apps.notifications.services import notify
from apps.points.models import Point
from apps.warehouse.models import Intake, IntakeItem

from .models import Complaint, ModerationDecision
from .services import decide

# --- Жалобы -----------------------------------------------------------------


class ComplaintSerializer(serializers.ModelSerializer):
    listing_id = serializers.IntegerField(read_only=True)
    listing_title = serializers.CharField(source="listing.title", read_only=True)
    listing_status = serializers.CharField(source="listing.status", read_only=True)
    author_id = serializers.IntegerField(read_only=True)
    author_name = serializers.CharField(source="author.first_name", read_only=True)

    class Meta:
        model = Complaint
        fields = [
            "id",
            "listing_id",
            "listing_title",
            "listing_status",
            "author_id",
            "author_name",
            "text",
            "status",
            "resolution",
            "created_at",
            "resolved_at",
        ]
        read_only_fields = fields


class ComplaintCreateSerializer(serializers.Serializer):
    text = serializers.CharField(max_length=1000, help_text="Что не так с объявлением")


class ComplaintDecisionSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=["resolve", "reject"])
    comment = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")
    block_listing = serializers.BooleanField(default=False, help_text="Заблокировать объявление (для resolve)")

    def validate(self, attrs):
        if attrs["block_listing"] and attrs["decision"] != "resolve":
            raise serializers.ValidationError({"block_listing": ["Блокировать можно только при решении resolve"]})
        if attrs["block_listing"] and not attrs["comment"].strip():
            raise serializers.ValidationError({"comment": ["Укажите причину блокировки"]})
        return attrs


class ComplaintCreateView(APIView):
    @extend_schema(
        operation_id="postListingsListingidComplaints",
        tags=["Объявления"],
        summary="Пожаловаться на объявление",
        description="Повторная жалоба того же участника, пока первая не разобрана, возвращает её (200).",
        request=ComplaintCreateSerializer,
        responses=with_errors({200: ComplaintSerializer, 201: ComplaintSerializer}, 400, 401, 403, 404),
    )
    def post(self, request, listingId):
        listing = Listing.objects.filter(pk=listingId, status__in=Listing.PUBLIC_STATUSES).first()
        if listing is None:
            raise NotFound("Объявление не найдено")
        if listing.owner_id == request.user.pk:
            raise PermissionDenied("Нельзя пожаловаться на своё объявление")
        serializer = ComplaintCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        existing = Complaint.objects.filter(listing=listing, author=request.user, status=Complaint.Status.OPEN).first()
        if existing is not None:
            return Response(ComplaintSerializer(existing).data)
        try:
            with transaction.atomic():
                complaint = Complaint.objects.create(
                    listing=listing, author=request.user, text=serializer.validated_data["text"].strip()
                )
        except IntegrityError:
            complaint = Complaint.objects.get(listing=listing, author=request.user, status=Complaint.Status.OPEN)
            return Response(ComplaintSerializer(complaint).data)
        return Response(ComplaintSerializer(complaint).data, status=status.HTTP_201_CREATED)


class AdminComplaintListView(GenericAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = ComplaintSerializer

    @extend_schema(
        operation_id="getAdminComplaints",
        tags=["Администратор"],
        summary="Жалобы",
        parameters=[
            OpenApiParameter("status", str, description="open, resolved или rejected", default="open"),
            OpenApiParameter("page", int, description="Номер страницы"),
            OpenApiParameter("page_size", int, description="Записей на странице"),
        ],
        responses=with_errors({200: ComplaintSerializer(many=True)}, 400, 401, 403),
    )
    def get(self, request):
        wanted = request.query_params.get("status", Complaint.Status.OPEN)
        if wanted not in Complaint.Status.values:
            raise serializers.ValidationError({"status": ["Неизвестный статус"]})
        complaints = Complaint.objects.filter(status=wanted).select_related("listing", "author")
        page = self.paginate_queryset(complaints)
        return self.get_paginated_response(ComplaintSerializer(page, many=True).data)


class AdminComplaintDecisionView(APIView):
    permission_classes = [IsAdminUser]

    @extend_schema(
        operation_id="postAdminComplaintsComplaintidDecision",
        tags=["Администратор"],
        summary="Разобрать жалобу",
        description="resolve — меры приняты (можно сразу заблокировать объявление), reject — жалоба отклонена.",
        request=ComplaintDecisionSerializer,
        responses=with_errors({200: ComplaintSerializer}, 400, 401, 403, 404, 409),
    )
    def post(self, request, complaintId):
        serializer = ComplaintDecisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        with transaction.atomic():
            complaint = Complaint.objects.select_for_update().select_related("listing").filter(pk=complaintId).first()
            if complaint is None:
                raise NotFound("Жалоба не найдена")
            if complaint.status != Complaint.Status.OPEN:
                raise Conflict("Жалоба уже разобрана")
            if data["block_listing"] and complaint.listing.status not in (
                Listing.Status.BLOCKED,
                Listing.Status.COMPLETED,
            ):
                decide(complaint.listing_id, request.user, ModerationDecision.Decision.BLOCK, data["comment"].strip())

            complaint.status = (
                Complaint.Status.RESOLVED if data["decision"] == "resolve" else Complaint.Status.REJECTED
            )
            complaint.resolution = data["comment"].strip()
            complaint.resolved_by = request.user
            complaint.resolved_at = timezone.now()
            complaint.save()
            verdict = "приняты меры" if complaint.status == Complaint.Status.RESOLVED else "жалоба отклонена"
            notify(
                complaint.author,
                Notification.Kind.COMPLAINT,
                f"Ваша жалоба на «{complaint.listing.title}» рассмотрена: {verdict}",
            )
        return Response(ComplaintSerializer(Complaint.objects.select_related("listing", "author").get(pk=complaint.pk)).data)


# --- Аналитика ----------------------------------------------------------------


class TopPointSerializer(serializers.Serializer):
    point_id = serializers.IntegerField()
    name = serializers.CharField()
    intakes = serializers.IntegerField()
    intake_kg = serializers.DecimalField(max_digits=14, decimal_places=3)


class AnalyticsSerializer(serializers.Serializer):
    users = serializers.IntegerField()
    points = serializers.IntegerField()
    listings_by_status = serializers.DictField(child=serializers.IntegerField())
    exchanges_completed = serializers.IntegerField()
    exchanges_in_progress = serializers.IntegerField()
    intakes = serializers.IntegerField()
    intake_kg = serializers.DecimalField(max_digits=14, decimal_places=3)
    complaints_open = serializers.IntegerField()
    eco_mass_kg = serializers.DecimalField(max_digits=14, decimal_places=3)
    eco_co2_kg = serializers.DecimalField(max_digits=14, decimal_places=3)
    eco_water_l = serializers.DecimalField(max_digits=16, decimal_places=3)
    top_points = TopPointSerializer(many=True)


class AdminAnalyticsView(APIView):
    permission_classes = [IsAdminUser]

    @extend_schema(
        operation_id="getAdminAnalytics",
        tags=["Администратор"],
        summary="Аналитика платформы",
        description="Сводка: пользователи, пункты, объявления, обмены, приём вещей, экоэффект платформы.",
        responses=with_errors({200: AnalyticsSerializer}, 401, 403),
    )
    def get(self, request):
        eco = EcoEvent.objects.aggregate(mass=Sum("mass_kg"), co2=Sum("co2_kg"), water=Sum("water_l"))
        top = (
            Point.objects.filter(is_active=True)
            .annotate(
                intakes_count=Count("intakes", distinct=True),
                kg=Coalesce(
                    Sum("intakes__items__weight_kg"),
                    Value(Decimal(0)),
                    output_field=DecimalField(max_digits=14, decimal_places=3),
                ),
            )
            .order_by("-kg", "id")[:5]
        )
        data = {
            "users": get_user_model().objects.filter(is_active=True).count(),
            "points": Point.objects.filter(is_active=True).count(),
            "listings_by_status": dict(
                Listing.objects.values_list("status").annotate(total=Count("id")).values_list("status", "total")
            ),
            "exchanges_completed": Exchange.objects.filter(status=Exchange.Status.COMPLETED).count(),
            "exchanges_in_progress": Exchange.objects.filter(status=Exchange.Status.IN_PROGRESS).count(),
            "intakes": Intake.objects.count(),
            "intake_kg": IntakeItem.objects.aggregate(kg=Sum("weight_kg"))["kg"] or 0,
            "complaints_open": Complaint.objects.filter(status=Complaint.Status.OPEN).count(),
            "eco_mass_kg": eco["mass"] or 0,
            "eco_co2_kg": eco["co2"] or 0,
            "eco_water_l": eco["water"] or 0,
            "top_points": [
                {"point_id": point.pk, "name": point.name, "intakes": point.intakes_count, "intake_kg": point.kg}
                for point in top
            ],
        }
        return Response(AnalyticsSerializer(data).data)


# --- Интеграции ---------------------------------------------------------------


class IntegrationSerializer(serializers.Serializer):
    key = serializers.CharField()
    name = serializers.CharField()
    status = serializers.ChoiceField(choices=["ok", "warning", "error"])
    detail = serializers.CharField()


def _check(key, name, probe):
    try:
        state, detail = probe()
    except Exception as exc:  # проверка не должна ронять страницу
        state, detail = "error", f"Ошибка: {exc.__class__.__name__}"
    return {"key": key, "name": name, "status": state, "detail": detail}


def _database():
    with connection.cursor() as cursor:
        cursor.execute("SELECT postgis_version()")
        version = cursor.fetchone()[0]
    return "ok", f"PostgreSQL + PostGIS {version.split()[0]}"


def _redis():
    marker = uuid.uuid4().hex
    cache.set("integrations-check", marker, 10)
    return ("ok", "Кэш и доставка сообщений чата работают") if cache.get("integrations-check") == marker else (
        "error",
        "Redis не отвечает",
    )


def _email():
    backend = settings.EMAIL_BACKEND.rsplit(".", 1)[-1]
    if "console" in settings.EMAIL_BACKEND or "locmem" in settings.EMAIL_BACKEND:
        return "warning", "Письма не отправляются, а пишутся в лог сервера (нужен SMTP-сервер)"
    return "ok", f"Отправка писем: {backend}"


def _media():
    name = default_storage.save(f"healthcheck/{uuid.uuid4().hex}.txt", ContentFile(b"ok"))
    default_storage.delete(name)
    return "ok", "Загрузка фото объявлений работает"


class AdminIntegrationsView(APIView):
    permission_classes = [IsAdminUser]

    @extend_schema(
        operation_id="getAdminIntegrations",
        tags=["Администратор"],
        summary="Состояние интеграций",
        description="Проверка внешних сервисов сервера: база, Redis, почта, хранилище фото.",
        responses=with_errors({200: IntegrationSerializer(many=True)}, 401, 403),
    )
    def get(self, request):
        checks = [
            _check("database", "База данных", _database),
            _check("redis", "Redis (кэш, чат в реальном времени)", _redis),
            _check("email", "Почта", _email),
            _check("media", "Хранилище фото", _media),
        ]
        return Response(IntegrationSerializer(checks, many=True).data)
