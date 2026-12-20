from django.urls import path

from . import views

urlpatterns = [
    path("me/notifications", views.MyNotificationsView.as_view(), name="me-notifications"),
    path("me/notifications/read", views.ReadNotificationsView.as_view(), name="me-notifications-read"),
    path("me/subscriptions", views.SubscriptionListView.as_view(), name="me-subscriptions"),
    path("me/subscriptions/<int:subscriptionId>", views.SubscriptionDetailView.as_view(), name="me-subscription"),
]
