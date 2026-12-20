from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.core.views import contract_schema, health

# Все методы из docs/openapi.yaml живут под /api/v1/
api_v1 = [
    path("", include("apps.accounts.urls")),       # /auth/*, /me, /me/email
    path("", include("apps.bonus.urls")),          # /me/points
    path("", include("apps.eco.urls")),            # /me/eco
    path("", include("apps.points.urls")),         # /points, /points/{id}
    path("", include("apps.warehouse.urls")),      # /points/{id}/intakes
    path("", include("apps.roles.urls")),          # /points/{id}/team, /points/{id}/team/{userId}
    path("", include("apps.shifts.urls")),         # /points/{id}/shifts, /shifts/{id}/*, /me/shifts
    path("", include("apps.listings.urls")),       # /categories, /uploads, /listings, /listings/{id}
    path("", include("apps.exchanges.urls")),      # /listings/{id}/exchanges, /me/exchanges, /exchanges/{id}/*
    path("", include("apps.chat.urls")),           # /chats, /chats/{id}/messages
    path("", include("apps.moderation.urls")),     # /admin/*, /listings/{id}/complaints
    path("", include("apps.notifications.urls")),  # /me/notifications, /me/subscriptions
    path("", include("apps.content.urls")),        # /articles, /promotions
    path("", include("apps.reviews.urls")),        # /users/{id}/reviews, /exchanges/{id}/review
]

urlpatterns = [
    path("health/", health, name="health"),
    # Загруженные фото объявлений (на хостинге можно выключить SERVE_MEDIA и отдавать через nginx)
    *(
        [re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT})]
        if settings.SERVE_MEDIA
        else []
    ),
    path("django-admin/", admin.site.urls),
    path("api/v1/", include(api_v1)),
    # Схема, сгенерированная из кода, — для сверки с docs/openapi.yaml
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger"),
    # Контракт из docs/openapi.yaml как есть
    path("api/contract/openapi.yaml", contract_schema, name="contract-schema"),
    path(
        "api/contract/",
        SpectacularSwaggerView.as_view(url_name="contract-schema"),
        name="contract-swagger",
    ),
]
