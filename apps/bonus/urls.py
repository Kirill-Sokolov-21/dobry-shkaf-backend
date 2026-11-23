from django.urls import path

from .views import MePointsView

urlpatterns = [
    path("me/points", MePointsView.as_view(), name="me-points"),
]
