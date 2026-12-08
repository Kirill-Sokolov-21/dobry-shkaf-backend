from django.urls import path

from . import views

urlpatterns = [
    path("categories", views.CategoryListView.as_view(), name="categories"),
    path("uploads", views.UploadView.as_view(), name="uploads"),
    path("listings", views.ListingListCreateView.as_view(), name="listings"),
    path("me/listings", views.MyListingsView.as_view(), name="me-listings"),
    path("listings/<int:listingId>", views.ListingDetailView.as_view(), name="listing-detail"),
    path("listings/<int:listingId>/favorite", views.FavoriteView.as_view(), name="listing-favorite"),
    path("me/favorites", views.MyFavoritesView.as_view(), name="me-favorites"),
]
