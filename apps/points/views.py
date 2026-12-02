from django.contrib.gis.db.models.functions import Distance
from django.contrib.gis.geos import Point as GeoPoint
from django.contrib.gis.measure import D
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.schema import with_errors

from .models import Point
from .serializers import PointQuerySerializer, PointSerializer
from .services import is_open

TAG = "Пункты на карте"


class PointListView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        operation_id="getPoints",
        tags=[TAG],
        summary="Список пунктов для карты и списка",
        parameters=[
            OpenApiParameter("category_id", int, description="Какую категорию принимает пункт"),
            OpenApiParameter("exchange_format", str, description="Формат обмена (пункт поддерживает его среди прочих)"),
            OpenApiParameter("open_now", bool, description="Только открытые сейчас"),
            OpenApiParameter("lat", float, description="Широта"),
            OpenApiParameter("lng", float, description="Долгота"),
            OpenApiParameter("radius_km", float, description="Радиус, км"),
        ],
        responses=with_errors({200: PointSerializer(many=True)}, 400),
        auth=[],
    )
    def get(self, request):
        query = PointQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data

        points = Point.objects.filter(is_active=True).prefetch_related("schedule", "accepted_categories")
        if "category_id" in params:
            points = points.filter(accepted_categories=params["category_id"])
        if "exchange_format" in params:
            points = points.filter(exchange_formats__contains=[params["exchange_format"]])
        if "lat" in params:
            origin = GeoPoint(params["lng"], params["lat"], srid=4326)
            points = points.annotate(distance=Distance("location", origin))
            if "radius_km" in params:
                points = points.filter(location__dwithin=(origin, D(km=params["radius_km"])))
            points = points.order_by("distance", "id")
        else:
            points = points.order_by("id")

        now = timezone.localtime()
        # Фильтр по одной категории даёт не больше одной строки на пункт, distinct не нужен
        result = list(points)
        if params["open_now"]:
            result = [p for p in result if is_open(p.schedule.all(), now)]
        return Response(PointSerializer(result, many=True, context={"now": now}).data)


class PointDetailView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        operation_id="getPointsPointid",
        tags=[TAG],
        summary="Карточка пункта",
        responses=with_errors({200: PointSerializer}, 404),
        auth=[],
    )
    def get(self, request, pointId):
        point = (
            Point.objects.filter(pk=pointId, is_active=True).prefetch_related("schedule", "accepted_categories").first()
        )
        if point is None:
            raise NotFound("Пункт не найден")
        return Response(PointSerializer(point).data)
