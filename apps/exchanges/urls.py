from django.urls import path

from . import views

urlpatterns = [
    path("listings/<int:listingId>/exchanges", views.StartExchangeView.as_view(), name="listing-exchanges"),
    path("me/exchanges", views.MyExchangesView.as_view(), name="me-exchanges"),
    path("exchanges/<int:exchangeId>/confirm", views.ConfirmView.as_view(), name="exchange-confirm"),
    path("exchanges/<int:exchangeId>/cancel", views.CancelView.as_view(), name="exchange-cancel"),
]
