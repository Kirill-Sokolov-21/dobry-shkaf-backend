from django.urls import path

from . import role_requests, views

urlpatterns = [
    path("points/<int:pointId>/team", views.TeamView.as_view(), name="point-team"),
    path("points/<int:pointId>/team/<int:userId>", views.TeamMemberView.as_view(), name="point-team-member"),
    path("me/role-requests", role_requests.MyRoleRequestsView.as_view(), name="me-role-requests"),
    path("admin/role-requests", role_requests.AdminRoleRequestListView.as_view(), name="admin-role-requests"),
    path(
        "admin/role-requests/<int:requestId>/decision",
        role_requests.AdminRoleRequestDecisionView.as_view(),
        name="admin-role-request-decision",
    ),
]
