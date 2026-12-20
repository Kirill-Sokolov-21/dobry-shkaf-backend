from django.urls import path

from . import views

urlpatterns = [
    path("articles", views.ArticleListView.as_view(), name="articles"),
    path("articles/<int:articleId>", views.ArticleDetailView.as_view(), name="article-detail"),
    path("promotions", views.PromotionListView.as_view(), name="promotions"),
    path("admin/articles", views.AdminArticleListView.as_view(), name="admin-articles"),
    path("admin/articles/<int:articleId>", views.AdminArticleDetailView.as_view(), name="admin-article"),
    path("admin/promotions", views.AdminPromotionListView.as_view(), name="admin-promotions"),
    path("admin/promotions/<int:promotionId>", views.AdminPromotionDetailView.as_view(), name="admin-promotion"),
]
