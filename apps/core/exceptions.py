"""Единый формат ошибок: {"message": "..."} (components.schemas.Error).

Для ошибок валидации дополнительно отдаём "errors" с подробностями по полям —
схема это допускает (дополнительные свойства не запрещены).
"""
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler


def _first_message(detail):
    if isinstance(detail, list):
        return _first_message(detail[0]) if detail else ""
    if isinstance(detail, dict):
        for key, value in detail.items():
            msg = _first_message(value)
            if key in ("non_field_errors", "detail"):
                return msg
            return f"{key}: {msg}"
        return ""
    return str(detail)


def api_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(exc, exceptions.ValidationError):
        data = {"message": _first_message(exc.detail) or "Некорректные данные", "errors": exc.detail}
    else:
        data = {"message": _first_message(response.data)}

    return Response(data, status=response.status_code, headers=_headers(response))


def _headers(response):
    return {k: v for k, v in response.items() if k in ("WWW-Authenticate", "Retry-After", "Allow")}


class Conflict(exceptions.APIException):
    """409 — например, вещь уже забронирована или обмен уже завершён."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Конфликт состояния"
    default_code = "conflict"
