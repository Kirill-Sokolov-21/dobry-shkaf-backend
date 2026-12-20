from django.contrib.auth import authenticate
from django.core import signing
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import AuthenticationFailed, NotFound, PermissionDenied, ValidationError
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import AllowAny, IsAdminUser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core.exceptions import Conflict
from apps.core.schema import with_errors
from apps.eco.achievements import check_achievements
from apps.notifications.subscriptions import send_promotion_reminders

from . import emails
from .models import User
from .serializers import (
    AuthResultSerializer,
    EmailSetSerializer,
    LoginSerializer,
    InfoMessageSerializer,
    MeUpdateSerializer,
    PublicUserSerializer,
    AdminUserSerializer,
    AdminUserUpdateSerializer,
    RegisterSerializer,
    UserSerializer,
)

PHONE_TAKEN = "Пользователь с таким номером телефона уже зарегистрирован"


def _auth_result(user):
    token, _ = Token.objects.get_or_create(user=user)
    return {"token": token.key, "user": UserSerializer(user).data}


class RegisterView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    @extend_schema(
        operation_id="postAuthRegister",
        tags=["Авторизация"],
        summary="Регистрация",
        request=RegisterSerializer,
        responses=with_errors({201: AuthResultSerializer}, 400, 409),
        auth=[],
    )
    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if User.objects.filter(phone=data["phone"]).exists():
            raise Conflict(PHONE_TAKEN)
        try:
            with transaction.atomic():
                user = User.objects.create_user(
                    phone=data["phone"],
                    password=data["password"],
                    first_name=data["first_name"],
                    personal_data_agreed_at=timezone.now(),
                )
        except IntegrityError as exc:  # одновременная регистрация того же номера
            raise Conflict(PHONE_TAKEN) from exc
        return Response(_auth_result(user), status=status.HTTP_201_CREATED)


class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    @extend_schema(
        operation_id="postAuthLogin",
        tags=["Авторизация"],
        summary="Вход",
        request=LoginSerializer,
        responses=with_errors({200: AuthResultSerializer}, 400, 401),
        auth=[],
    )
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate(
            request, phone=serializer.validated_data["phone"], password=serializer.validated_data["password"]
        )
        if user is None:
            raise AuthenticationFailed("Неверный номер телефона или пароль")
        user.last_login = timezone.now()
        user.save(update_fields=["last_login"])
        return Response(_auth_result(user))


class MeView(APIView):
    @extend_schema(
        operation_id="getMe",
        tags=["Профиль"],
        summary="Мой профиль",
        responses=with_errors({200: UserSerializer}, 401),
    )
    def get(self, request):
        return Response(UserSerializer(request.user).data)

    @extend_schema(
        operation_id="patchMe",
        tags=["Профиль"],
        summary="Изменить мои данные",
        description="Имя, фамилия, дата рождения, пол, телефон, город, адрес. Занятый телефон — 409.",
        request=MeUpdateSerializer,
        responses=with_errors({200: UserSerializer}, 400, 401, 409),
    )
    def patch(self, request):
        serializer = MeUpdateSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        phone = serializer.validated_data.get("phone")
        if phone and User.objects.filter(phone=phone).exclude(pk=request.user.pk).exists():
            raise Conflict(PHONE_TAKEN)
        try:
            with transaction.atomic():
                serializer.save()
        except IntegrityError:
            raise Conflict(PHONE_TAKEN) from None
        if serializer.validated_data.get("promo_reminders"):
            send_promotion_reminders(request.user)  # акция может начаться уже сегодня
        check_achievements(request.user)
        return Response(UserSerializer(request.user).data)


class MeEmailView(APIView):
    @extend_schema(
        operation_id="putMeEmail",
        tags=["Профиль"],
        summary="Подключить почту",
        request=EmailSetSerializer,
        responses=with_errors({200: UserSerializer}, 400, 401, 409),
    )
    def put(self, request):
        serializer = EmailSetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]
        user = request.user

        if user.email == email and user.email_confirmed:
            return Response(UserSerializer(user).data)
        if User.objects.filter(email__iexact=email).exclude(pk=user.pk).exists():
            raise Conflict("Эта почта уже подключена к другому аккаунту")

        user.email = email
        user.email_confirmed = False
        try:
            user.save(update_fields=["email", "email_confirmed"])
        except IntegrityError as exc:
            raise Conflict("Эта почта уже подключена к другому аккаунту") from exc
        emails.send_confirmation(request, user)
        return Response(UserSerializer(user).data)


class UserLookupView(APIView):
    """Волонтёр вводит ID участника и видит его имя (сценарий приёма вещей)."""

    @extend_schema(
        operation_id="getUsersUserid",
        tags=["Работа пункта"],
        summary="Найти участника по ID",
        description="Доступно команде любого пункта и администратору. Отдаёт только ID и имя.",
        responses=with_errors({200: PublicUserSerializer}, 401, 403, 404),
    )
    def get(self, request, userId):
        from apps.roles.models import PointMembership

        if not (request.user.is_staff or PointMembership.objects.filter(user=request.user).exists()):
            raise PermissionDenied("Искать участников могут только сотрудники пунктов")
        user = User.objects.filter(pk=userId, is_active=True).first()
        if user is None:
            raise NotFound("Участник с таким ID не найден")
        return Response(PublicUserSerializer(user).data)


class AdminUserListView(GenericAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = AdminUserSerializer

    @extend_schema(
        operation_id="getAdminUsers",
        tags=["Администратор"],
        summary="Пользователи",
        description="Поиск по имени, телефону или ID. Сначала новые.",
        parameters=[
            OpenApiParameter("q", str, description="Имя, телефон или ID"),
            OpenApiParameter("page", int, description="Номер страницы"),
            OpenApiParameter("page_size", int, description="Записей на странице"),
        ],
        responses=with_errors({200: AdminUserSerializer(many=True)}, 401, 403),
    )
    def get(self, request):
        users = User.objects.prefetch_related("memberships__point").order_by("-date_joined", "-id")
        q = request.query_params.get("q", "").strip()
        if q:
            condition = Q(first_name__icontains=q) | Q(phone__icontains=q)
            if q.isdigit():
                condition |= Q(pk=int(q))
            users = users.filter(condition)
        page = self.paginate_queryset(users)
        return self.get_paginated_response(AdminUserSerializer(page, many=True).data)


class AdminUserDetailView(APIView):
    permission_classes = [IsAdminUser]

    @extend_schema(
        operation_id="patchAdminUsersUserid",
        tags=["Администратор"],
        summary="Выдать или снять права администратора",
        request=AdminUserUpdateSerializer,
        responses=with_errors({200: AdminUserSerializer}, 400, 401, 403, 404),
    )
    def patch(self, request, userId):
        serializer = AdminUserUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = User.objects.filter(pk=userId).first()
        if user is None:
            raise NotFound("Пользователь не найден")
        is_admin = serializer.validated_data["is_admin"]
        if user.pk == request.user.pk and not is_admin:
            raise ValidationError({"is_admin": ["Нельзя снять права администратора с самого себя"]})
        user.is_staff = is_admin
        user.save(update_fields=["is_staff"])
        return Response(AdminUserSerializer(user).data)


class EmailConfirmView(APIView):
    """Переход по ссылке из письма. В контракте его нет: это служебный адрес для письма."""

    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        operation_id="getAuthEmailConfirm",
        tags=["Профиль"],
        summary="Подтвердить почту по ссылке из письма",
        parameters=[OpenApiParameter("token", str, required=True, description="Токен из письма")],
        responses=with_errors({200: InfoMessageSerializer}, 400),
        auth=[],
    )
    def get(self, request):
        invalid = ValidationError({"token": ["Ссылка недействительна или устарела"]})
        try:
            payload = emails.read_token(request.query_params.get("token", ""))
        except signing.BadSignature as exc:
            raise invalid from exc
        updated = User.objects.filter(pk=payload["uid"], email=payload["email"]).update(email_confirmed=True)
        if not updated:  # почту успели сменить — старая ссылка больше не действует
            raise invalid
        return Response({"message": "Почта подтверждена"})
