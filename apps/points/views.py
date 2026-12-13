from django.contrib.gis.db.models.functions import Distance
from django.contrib.gis.geos import Point as GeoPoint
from django.contrib.gis.measure import D
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.schema import with_errors

from .models import Point, PointFavorite
from .serializers import PointQuerySerializer, PointSerializer, PointWriteSerializer
from .services import is_open

TAG = "Пункты на карте"


def _point_data(point_id):
    point = Point.objects.prefetch_related("schedule", "accepted_categories").get(pk=point_id)
    return PointSerializer(point).data


class _PublicRead(APIView):
    """Читать пункты может кто угодно, менять — только вошедшие (права проверяет метод)."""

    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsAuthenticated()]


class PointListView(_PublicRead):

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

    @extend_schema(
        operation_id="postPoints",
        tags=[TAG],
        summary="Создать пункт",
        description="Только администратор.",
        request=PointWriteSerializer,
        responses=with_errors({201: PointSerializer}, 400, 401, 403),
    )
    def post(self, request):
        if not request.user.is_staff:
            raise PermissionDenied("Создавать пункты может только администратор")
        serializer = PointWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        point = serializer.save()
        return Response(_point_data(point.pk), status=status.HTTP_201_CREATED)


class PointDetailView(_PublicRead):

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

    @extend_schema(
        operation_id="patchPointsPointid",
        tags=[TAG],
        summary="Изменить пункт",
        description="Администратор — любой пункт, организатор — свой.",
        request=PointWriteSerializer,
        responses=with_errors({200: PointSerializer}, 400, 401, 403, 404),
    )
    def patch(self, request, pointId):
        point = Point.objects.filter(pk=pointId, is_active=True).first()
        if point is None:
            raise NotFound("Пункт не найден")
        if not (request.user.is_staff or request.user.has_perm("points.manage_team", point)):
            raise PermissionDenied("Изменять пункт могут его организатор и администратор")
        serializer = PointWriteSerializer(point, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(_point_data(point.pk))

    @extend_schema(
        operation_id="deletePointsPointid",
        tags=[TAG],
        summary="Убрать пункт с карты",
        description="Только администратор. Пункт скрывается, история приёмов и смен сохраняется.",
        responses=with_errors({204: None}, 401, 403, 404),
    )
    def delete(self, request, pointId):
        if not request.user.is_staff:
            raise PermissionDenied("Убирать пункты может только администратор")
        updated = Point.objects.filter(pk=pointId, is_active=True).update(is_active=False)
        if not updated:
            raise NotFound("Пункт не найден")
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- Избранные пункты ----------------------------------------------------------


class PointFavoriteView(APIView):
    @extend_schema(
        operation_id="putPointsPointidFavorite",
        tags=["Пункты"],
        summary="Добавить пункт в избранное",
        request=None,
        responses=with_errors({204: None}, 401, 404),
    )
    def put(self, request, pointId):
        point = Point.objects.filter(pk=pointId, is_active=True).first()
        if point is None:
            raise NotFound("Пункт не найден")
        PointFavorite.objects.get_or_create(user=request.user, point=point)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(
        operation_id="deletePointsPointidFavorite",
        tags=["Пункты"],
        summary="Убрать пункт из избранного",
        responses=with_errors({204: None}, 401),
    )
    def delete(self, request, pointId):
        PointFavorite.objects.filter(user=request.user, point_id=pointId).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class MyFavoritePointsView(APIView):
    @extend_schema(
        operation_id="getMeFavoritePoints",
        tags=["Профиль"],
        summary="ID избранных пунктов",
        responses=with_errors({200: OpenApiResponse(response={"type": "array", "items": {"type": "integer"}}, description="ID пунктов")}, 401),
    )
    def get(self, request):
        ids = PointFavorite.objects.filter(user=request.user, point__is_active=True).values_list("point_id", flat=True)
        return Response(list(ids))
