from django.contrib import admin

from .models import PointsEntry


@admin.register(PointsEntry)
class PointsEntryAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "amount", "reason", "event_key", "created_at")
    list_filter = ("reason",)
    search_fields = ("user__phone", "event_key")
    raw_id_fields = ("user",)
