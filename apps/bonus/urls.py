from django.urls import path

from .views import AdminPointsGrantView, MePointsView

urlpatterns = [
    path("me/points", MePointsView.as_view(), name="me-points"),
    path("admin/users/<int:userId>/points", AdminPointsGrantView.as_view(), name="admin-user-points"),
]
