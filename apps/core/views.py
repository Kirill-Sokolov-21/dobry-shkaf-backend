from django.conf import settings
from django.db import connection
from django.http import FileResponse, JsonResponse

CONTRACT_PATH = settings.BASE_DIR / "docs" / "openapi.yaml"


def health(request):
    """Проверка живости для Docker/балансировщика (не входит в контракт API)."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return JsonResponse({"status": "ok"})


def contract_schema(request):
    """Исходный контракт docs/openapi.yaml как есть (открывается в браузере текстом)."""
    return FileResponse(open(CONTRACT_PATH, "rb"), content_type="text/yaml; charset=utf-8")
