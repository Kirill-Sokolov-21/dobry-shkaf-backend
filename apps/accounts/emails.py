"""Подтверждение почты по ссылке из письма (подписанный токен, без отдельной таблицы)."""
from urllib.parse import urlencode

from django.conf import settings
from django.core import signing
from django.core.mail import send_mail
from django.urls import reverse

SALT = "accounts.email-confirm"


def make_token(user) -> str:
    return signing.dumps({"uid": user.pk, "email": user.email}, salt=SALT)


def read_token(token: str) -> dict:
    """Возвращает {"uid", "email"} или бросает signing.BadSignature (в т.ч. SignatureExpired)."""
    return signing.loads(token, salt=SALT, max_age=settings.EMAIL_CONFIRM_MAX_AGE_SECONDS)


def send_confirmation(request, user) -> None:
    link = request.build_absolute_uri(reverse("email-confirm")) + "?" + urlencode({"token": make_token(user)})
    send_mail(
        subject="Подтвердите почту — Добрый Шкаф",
        message=(
            f"{user.first_name}, здравствуйте!\n\n"
            f"Чтобы подтвердить почту, перейдите по ссылке:\n{link}\n\n"
            "Если вы не подключали почту на сайте «Добрый Шкаф», просто проигнорируйте это письмо."
        ),
        from_email=None,
        recipient_list=[user.email],
    )
