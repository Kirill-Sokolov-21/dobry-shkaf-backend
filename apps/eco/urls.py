from django.urls import path

from .views import MeAchievementsView, MeEcoView

urlpatterns = [
    path("me/eco", MeEcoView.as_view(), name="me-eco"),
    path("me/achievements", MeAchievementsView.as_view(), name="me-achievements"),
]
