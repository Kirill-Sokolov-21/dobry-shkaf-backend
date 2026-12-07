from django.contrib import admin

from .models import ModerationDecision


@admin.register(ModerationDecision)
class ModerationDecisionAdmin(admin.ModelAdmin):
    list_display = ("id", "listing", "admin", "decision", "reason", "created_at")
    list_filter = ("decision",)
    raw_id_fields = ("listing", "admin")


from .models import Complaint  # noqa: E402


@admin.register(Complaint)
class ComplaintAdmin(admin.ModelAdmin):
    list_display = ("id", "listing", "author", "status", "created_at", "resolved_by")
    list_filter = ("status",)
    raw_id_fields = ("listing", "author", "resolved_by")
