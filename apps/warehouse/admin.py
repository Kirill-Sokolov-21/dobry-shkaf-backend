from django.contrib import admin

from .models import Intake, IntakeItem


class IntakeItemInline(admin.TabularInline):
    model = IntakeItem
    extra = 0


@admin.register(Intake)
class IntakeAdmin(admin.ModelAdmin):
    list_display = ("id", "point", "user", "accepted_by", "points_added", "created_at")
    list_filter = ("point",)
    raw_id_fields = ("user", "accepted_by")
    inlines = [IntakeItemInline]
