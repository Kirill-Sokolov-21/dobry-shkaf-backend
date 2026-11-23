from django.contrib import admin

from .models import ModerationDecision


@admin.register(ModerationDecision)
class ModerationDecisionAdmin(admin.ModelAdmin):
    list_display = ("id", "listing", "admin", "decision", "reason", "created_at")
    list_filter = ("decision",)
    raw_id_fields = ("listing", "admin")
