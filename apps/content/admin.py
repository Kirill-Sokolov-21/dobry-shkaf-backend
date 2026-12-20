from django.contrib import admin

from .models import Article, Promotion


@admin.register(Article)
class ArticleAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "category", "is_published", "created_at")
    list_filter = ("category", "is_published")


@admin.register(Promotion)
class PromotionAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "point", "starts_at", "ends_at", "is_published")
    raw_id_fields = ("point",)
