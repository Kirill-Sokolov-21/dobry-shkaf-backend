from django.urls import path

from . import views

urlpatterns = [
    path("listings/<int:listingId>/reserve", views.ReserveView.as_view(), name="listing-reserve"),
    path("exchanges/<int:exchangeId>/confirm", views.ConfirmView.as_view(), name="exchange-confirm"),
]
