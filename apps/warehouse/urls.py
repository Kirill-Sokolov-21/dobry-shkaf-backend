from django.urls import path

from . import views

urlpatterns = [
    path("points/<int:pointId>/intakes", views.IntakeCreateView.as_view(), name="point-intakes"),
    path("points/<int:pointId>/stock", views.StockView.as_view(), name="point-stock"),
    path("points/<int:pointId>/operations", views.OperationsView.as_view(), name="point-operations"),
    path("points/<int:pointId>/issues", views.IssueCreateView.as_view(), name="point-issues"),
    path("points/<int:pointId>/writeoffs", views.WriteOffCreateView.as_view(), name="point-writeoffs"),
    path("points/<int:pointId>/report", views.ReportView.as_view(), name="point-report"),
]
