"""Общие куски для описания методов в drf-spectacular (сверка с docs/openapi.yaml)."""
from drf_spectacular.utils import OpenApiResponse
from rest_framework import serializers


class ErrorSerializer(serializers.Serializer):
    message = serializers.CharField()


_ERROR = OpenApiResponse(ErrorSerializer, description="Ошибка (400, 401, 403, 404 или 409)")


def with_errors(responses, *codes):
    """Добавляет к успешным ответам описания ошибок в формате {"message": "..."}."""
    return {**responses, **{code: _ERROR for code in codes}}
