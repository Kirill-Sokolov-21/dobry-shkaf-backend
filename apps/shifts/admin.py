from django.contrib import admin

from .models import Shift, ShiftSignup


class ShiftSignupInline(admin.TabularInline):
    model = ShiftSignup
    extra = 0
    raw_id_fields = ("user",)


@admin.register(Shift)
class ShiftAdmin(admin.ModelAdmin):
    list_display = ("id", "point", "starts_at", "ends_at", "capacity", "note")
    list_filter = ("point",)
    date_hierarchy = "starts_at"
    inlines = [ShiftSignupInline]
