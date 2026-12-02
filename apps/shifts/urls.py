from django.urls import path

from . import views

urlpatterns = [
    path("points/<int:pointId>/shifts", views.PointShiftsView.as_view(), name="point-shifts"),
    path("shifts/<int:shiftId>", views.ShiftView.as_view(), name="shift"),
    path("shifts/<int:shiftId>/signup", views.ShiftSignupView.as_view(), name="shift-signup"),
    path("shifts/<int:shiftId>/check-in", views.CheckInView.as_view(), name="shift-check-in"),
    path("shifts/<int:shiftId>/check-out", views.CheckOutView.as_view(), name="shift-check-out"),
    path("me/shifts", views.MyShiftsView.as_view(), name="me-shifts"),
]
