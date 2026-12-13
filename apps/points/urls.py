from django.urls import path

from . import views

# Имена параметров пути совпадают с docs/openapi.yaml ({pointId}) — так проще сверять схему
urlpatterns = [
    path("points", views.PointListView.as_view(), name="points"),
    path("points/<int:pointId>", views.PointDetailView.as_view(), name="point-detail"),
    path("points/<int:pointId>/favorite", views.PointFavoriteView.as_view(), name="point-favorite"),
    path("me/favorite-points", views.MyFavoritePointsView.as_view(), name="me-favorite-points"),
]
