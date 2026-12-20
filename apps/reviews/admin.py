from django.contrib import admin

from .models import Review


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("id", "author", "target", "rating", "text", "is_hidden", "created_at")
    list_filter = ("rating", "is_hidden")
    raw_id_fields = ("exchange", "author", "target")
