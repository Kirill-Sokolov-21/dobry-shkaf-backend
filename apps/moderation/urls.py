from django.urls import path

from . import admin_views, views

urlpatterns = [
    path("admin/listings", views.AdminListingListView.as_view(), name="admin-listings"),
    path(
        "admin/listings/<int:listingId>/decision",
        views.ListingDecisionView.as_view(),
        name="admin-listing-decision",
    ),
    path("listings/<int:listingId>/complaints", admin_views.ComplaintCreateView.as_view(), name="listing-complaints"),
    path("admin/complaints", admin_views.AdminComplaintListView.as_view(), name="admin-complaints"),
    path(
        "admin/complaints/<int:complaintId>/decision",
        admin_views.AdminComplaintDecisionView.as_view(),
        name="admin-complaint-decision",
    ),
    path("admin/analytics", admin_views.AdminAnalyticsView.as_view(), name="admin-analytics"),
    path("admin/integrations", admin_views.AdminIntegrationsView.as_view(), name="admin-integrations"),
]
