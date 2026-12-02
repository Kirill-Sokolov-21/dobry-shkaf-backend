"""График смен пункта.

* смены видит и на них записывается команда пункта (волонтёры и организаторы);
* создаёт и удаляет смены организатор пункта или администратор;
* отметиться о приходе можно за 30 минут до начала и до конца смены,
  отписаться — только до начала.
"""
from datetime import datetime, time, timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import Conflict
from apps.core.schema import with_errors
from apps.points.models import Point
from apps.roles.models import PointMembership

from .models import Shift, ShiftSignup

TAG = "Работа пункта"
CHECK_IN_EARLY = timedelta(minutes=30)
MAX_SHIFT = timedelta(hours=24)
DEFAULT_PERIOD_DAYS = 14


class ShiftVolunteerSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(read_only=True)
    first_name = serializers.CharField(source="user.first_name", read_only=True)

    class Meta:
        model = ShiftSignup
        fields = ["user_id", "first_name", "checked_in_at", "checked_out_at"]
        read_only_fields = fields


class ShiftSerializer(serializers.ModelSerializer):
    point_id = serializers.IntegerField(read_only=True)
    point_name = serializers.CharField(source="point.name", read_only=True)
    volunteers = ShiftVolunteerSerializer(source="signups", many=True, read_only=True)
    signed_up = serializers.SerializerMethodField()

    class Meta:
        model = Shift
        fields = [
            "id",
            "point_id",
            "point_name",
            "starts_at",
            "ends_at",
            "capacity",
            "note",
            "volunteers",
            "signed_up",
        ]
        read_only_fields = fields

    def get_signed_up(self, shift) -> bool:
        user = self.context["request"].user
        return any(signup.user_id == user.pk for signup in shift.signups.all())


class ShiftCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Shift
        fields = ["starts_at", "ends_at", "capacity", "note"]
        extra_kwargs = {"capacity": {"min_value": 1, "max_value": 50}}

    def validate(self, attrs):
        if attrs["ends_at"] <= attrs["starts_at"]:
            raise serializers.ValidationError({"ends_at": ["Конец смены должен быть позже начала"]})
        if attrs["ends_at"] - attrs["starts_at"] > MAX_SHIFT:
            raise serializers.ValidationError({"ends_at": ["Смена не может быть длиннее суток"]})
        if attrs["ends_at"] <= timezone.now():
            raise serializers.ValidationError({"starts_at": ["Нельзя создать смену в прошлом"]})
        return attrs


class PeriodSerializer(serializers.Serializer):
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)


def _shifts():
    return Shift.objects.select_related("point").prefetch_related("signups__user")


def _point(point_id) -> Point:
    point = Point.objects.filter(pk=point_id, is_active=True).first()
    if point is None:
        raise NotFound("Пункт не найден")
    return point


def _is_team(user, point) -> bool:
    return user.is_staff or PointMembership.objects.filter(user=user, point=point).exists()


def _can_manage(user, point) -> bool:
    return user.is_staff or user.has_perm("points.manage_team", point)


def _shift_for_team(user, shift_id) -> Shift:
    shift = _shifts().filter(pk=shift_id, point__is_active=True).first()
    if shift is None or not _is_team(user, shift.point):
        raise NotFound("Смена не найдена")
    return shift


def _respond(request, shift, code=status.HTTP_200_OK):
    shift = _shifts().get(pk=shift.pk)
    return Response(ShiftSerializer(shift, context={"request": request}).data, status=code)


class PointShiftsView(APIView):
    @extend_schema(
        operation_id="getPointsPointidShifts",
        tags=[TAG],
        summary="График смен пункта",
        description="Для команды пункта. По умолчанию — с сегодняшнего дня на две недели вперёд.",
        parameters=[
            OpenApiParameter("date_from", str, description="С какой даты (ГГГГ-ММ-ДД)"),
            OpenApiParameter("date_to", str, description="По какую дату включительно (ГГГГ-ММ-ДД)"),
        ],
        responses=with_errors({200: ShiftSerializer(many=True)}, 400, 401, 403, 404),
    )
    def get(self, request, pointId):
        point = _point(pointId)
        if not _is_team(request.user, point):
            raise PermissionDenied("График смен видит только команда пункта")
        period = PeriodSerializer(data=request.query_params)
        period.is_valid(raise_exception=True)
        today = timezone.localdate()
        date_from = period.validated_data.get("date_from", today)
        date_to = period.validated_data.get("date_to", date_from + timedelta(days=DEFAULT_PERIOD_DAYS))
        tz = timezone.get_current_timezone()
        shifts = _shifts().filter(
            point=point,
            ends_at__gte=datetime.combine(date_from, time.min, tz),
            starts_at__lt=datetime.combine(date_to + timedelta(days=1), time.min, tz),
        )
        return Response(ShiftSerializer(shifts, many=True, context={"request": request}).data)

    @extend_schema(
        operation_id="postPointsPointidShifts",
        tags=[TAG],
        summary="Создать смену",
        description="Организатор пункта или администратор.",
        request=ShiftCreateSerializer,
        responses=with_errors({201: ShiftSerializer}, 400, 401, 403, 404),
    )
    def post(self, request, pointId):
        point = _point(pointId)
        if not _can_manage(request.user, point):
            raise PermissionDenied("Создавать смены могут организатор пункта и администратор")
        serializer = ShiftCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        shift = serializer.save(point=point, created_by=request.user)
        return _respond(request, shift, status.HTTP_201_CREATED)


class ShiftView(APIView):
    @extend_schema(
        operation_id="deleteShiftsShiftid",
        tags=[TAG],
        summary="Удалить смену",
        responses=with_errors({204: None}, 401, 403, 404),
    )
    def delete(self, request, shiftId):
        shift = _shift_for_team(request.user, shiftId)
        if not _can_manage(request.user, shift.point):
            raise PermissionDenied("Удалять смены могут организатор пункта и администратор")
        shift.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ShiftSignupView(APIView):
    @extend_schema(
        operation_id="postShiftsShiftidSignup",
        tags=[TAG],
        summary="Записаться на смену",
        request=None,
        responses=with_errors({200: ShiftSerializer, 201: ShiftSerializer}, 401, 404, 409),
    )
    def post(self, request, shiftId):
        with transaction.atomic():
            shift = _shift_for_team(request.user, shiftId)
            Shift.objects.select_for_update().filter(pk=shift.pk).first()  # очередь на последнее место
            if shift.signups.filter(user=request.user).exists():
                return _respond(request, shift)
            if shift.ends_at <= timezone.now():
                raise Conflict("Смена уже закончилась")
            if shift.signups.count() >= shift.capacity:
                raise Conflict("На смену уже записалось нужное число людей")
            try:
                with transaction.atomic():
                    ShiftSignup.objects.create(shift=shift, user=request.user)
            except IntegrityError:
                return _respond(request, shift)
        return _respond(request, shift, status.HTTP_201_CREATED)

    @extend_schema(
        operation_id="deleteShiftsShiftidSignup",
        tags=[TAG],
        summary="Отписаться от смены",
        description="Только до начала смены.",
        responses=with_errors({204: None}, 401, 404, 409),
    )
    def delete(self, request, shiftId):
        shift = _shift_for_team(request.user, shiftId)
        signup = shift.signups.filter(user=request.user).first()
        if signup is None:
            raise NotFound("Вы не записаны на эту смену")
        if shift.starts_at <= timezone.now():
            raise Conflict("Смена уже началась — отписаться нельзя")
        signup.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


def _own_signup(request, shift_id):
    shift = _shift_for_team(request.user, shift_id)
    signup = shift.signups.filter(user=request.user).first()
    if signup is None:
        raise NotFound("Вы не записаны на эту смену")
    return shift, signup


class CheckInView(APIView):
    @extend_schema(
        operation_id="postShiftsShiftidCheckIn",
        tags=[TAG],
        summary="Отметить приход на смену",
        description="Можно за 30 минут до начала и до конца смены.",
        request=None,
        responses=with_errors({200: ShiftSerializer}, 401, 404, 409),
    )
    def post(self, request, shiftId):
        shift, signup = _own_signup(request, shiftId)
        now = timezone.now()
        if signup.checked_in_at is None:
            if now < shift.starts_at - CHECK_IN_EARLY:
                raise Conflict("Отметиться можно не раньше чем за 30 минут до начала смены")
            if now > shift.ends_at:
                raise Conflict("Смена уже закончилась")
            signup.checked_in_at = now
            signup.save(update_fields=["checked_in_at"])
        return _respond(request, shift)


class CheckOutView(APIView):
    @extend_schema(
        operation_id="postShiftsShiftidCheckOut",
        tags=[TAG],
        summary="Отметить уход со смены",
        request=None,
        responses=with_errors({200: ShiftSerializer}, 401, 404, 409),
    )
    def post(self, request, shiftId):
        shift, signup = _own_signup(request, shiftId)
        if signup.checked_in_at is None:
            raise Conflict("Сначала отметьте приход")
        if signup.checked_out_at is None:
            signup.checked_out_at = timezone.now()
            signup.save(update_fields=["checked_out_at"])
        return _respond(request, shift)


class MyShiftsView(APIView):
    @extend_schema(
        operation_id="getMeShifts",
        tags=[TAG],
        summary="Мои смены",
        description="Смены, на которые я записан и которые ещё не закончились.",
        responses=with_errors({200: ShiftSerializer(many=True)}, 401),
    )
    def get(self, request):
        shifts = _shifts().filter(signups__user=request.user, ends_at__gte=timezone.now(), point__is_active=True)
        return Response(ShiftSerializer(shifts, many=True, context={"request": request}).data)
