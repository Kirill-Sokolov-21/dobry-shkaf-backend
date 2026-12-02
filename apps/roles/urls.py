from django.urls import path

from . import views

urlpatterns = [
    path("points/<int:pointId>/team", views.TeamView.as_view(), name="point-team"),
    path("points/<int:pointId>/team/<int:userId>", views.TeamMemberView.as_view(), name="point-team-member"),
]
