from django.urls import path

from . import views

urlpatterns = [
    path("exchanges/<int:exchangeId>/review", views.ReviewCreateView.as_view(), name="exchange-review"),
    path("users/<int:userId>/reviews", views.UserReviewsView.as_view(), name="user-reviews"),
    path("me/reviews", views.MyReviewsView.as_view(), name="me-reviews"),
    path("admin/reviews", views.AdminReviewListView.as_view(), name="admin-reviews"),
    path("admin/reviews/<int:reviewId>", views.AdminReviewDetailView.as_view(), name="admin-review"),
]
