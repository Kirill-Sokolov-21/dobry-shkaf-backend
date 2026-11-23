from django.urls import path

from . import views

urlpatterns = [
    path("admin/listings", views.AdminListingListView.as_view(), name="admin-listings"),
    path(
        "admin/listings/<int:listingId>/decision",
        views.ListingDecisionView.as_view(),
        name="admin-listing-decision",
    ),
]
