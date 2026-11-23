from django.urls import path

from .views import IntakeCreateView

urlpatterns = [
    path("points/<int:pointId>/intakes", IntakeCreateView.as_view(), name="point-intakes"),
]
