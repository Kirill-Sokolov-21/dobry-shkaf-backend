from django.urls import path

from .views import MeEcoView

urlpatterns = [
    path("me/eco", MeEcoView.as_view(), name="me-eco"),
]
