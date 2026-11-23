from django.urls import path

from . import views

# Имена параметров пути совпадают с docs/openapi.yaml ({pointId}) — так проще сверять схему
urlpatterns = [
    path("points", views.PointListView.as_view(), name="points"),
    path("points/<int:pointId>", views.PointDetailView.as_view(), name="point-detail"),
]
