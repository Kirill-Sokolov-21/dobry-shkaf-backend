"""Вход через VK ID.

Фронтенд проходит авторизацию VK ID (OAuth 2.1 + PKCE) и получает access token.
Сервер не доверяет присланным данным профиля: он сам спрашивает у VK ID, чей это
токен (POST https://id.vk.com/oauth2/user_info), и по user_id находит или создаёт участника.
"""
import json
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed, APIException
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core.schema import with_errors

from .models import User
from .serializers import AuthResultSerializer

USER_INFO_URL = "https://id.vk.com/oauth2/user_info"
TIMEOUT_SECONDS = 10


class VkUnavailable(APIException):
    status_code = 503
    default_detail = "VK ID сейчас недоступен, попробуйте позже"


class VkLoginSerializer(serializers.Serializer):
    access_token = serializers.CharField(help_text="Access token, полученный фронтендом от VK ID")


def fetch_vk_user(access_token: str) -> dict:
    """Профиль владельца токена по данным VK ID: {user_id, first_name, last_name, avatar, email}."""
    if not settings.VK_APP_ID:
        raise VkUnavailable("Вход через VK не настроен на сервере (нет VK_APP_ID)")
    body = urllib.parse.urlencode({"client_id": settings.VK_APP_ID, "access_token": access_token}).encode()
    request = urllib.request.Request(USER_INFO_URL, data=body, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310 — адрес фиксированный
            payload = json.loads(response.read().decode())
    except urllib.error.HTTPError as error:
        try:
            payload = json.loads(error.read().decode())
        except ValueError:
            raise VkUnavailable() from error
    except (urllib.error.URLError, TimeoutError, ValueError) as error:
        raise VkUnavailable() from error

    user = payload.get("user") if isinstance(payload, dict) else None
    if not user or not user.get("user_id"):
        raise AuthenticationFailed("VK ID не подтвердил вход, попробуйте ещё раз")
    return user


class VkLoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    @extend_schema(
        operation_id="postAuthVk",
        tags=["Авторизация"],
        summary="Вход через VK ID",
        description=(
            "Фронтенд передаёт access token VK ID. Сервер проверяет его в VK ID и находит участника по VK ID "
            "или регистрирует нового (без телефона и пароля)."
        ),
        request=VkLoginSerializer,
        responses=with_errors({200: AuthResultSerializer}, 400, 401),
        auth=[],
    )
    def post(self, request):
        from .views import _auth_result

        serializer = VkLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        vk_user = fetch_vk_user(serializer.validated_data["access_token"])
        vk_id = str(vk_user["user_id"])

        user = User.objects.filter(vk_id=vk_id).first()
        if user is None:
            email = (vk_user.get("email") or "").strip().lower() or None
            if email and User.objects.filter(email=email).exists():
                email = None  # почта уже занята другим аккаунтом — не привязываем
            try:
                with transaction.atomic():
                    user = User.objects.create(
                        vk_id=vk_id,
                        first_name=(vk_user.get("first_name") or "Участник")[:150],
                        email=email,
                        avatar_url=(vk_user.get("avatar") or "")[:200],
                        personal_data_agreed_at=timezone.now(),
                    )
                    user.set_unusable_password()
                    user.save(update_fields=["password"])
            except IntegrityError:
                user = User.objects.get(vk_id=vk_id)
        if not user.is_active:
            raise AuthenticationFailed("Аккаунт заблокирован")
        user.last_login = timezone.now()
        user.save(update_fields=["last_login"])
        return Response(_auth_result(user))
