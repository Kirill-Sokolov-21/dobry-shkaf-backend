from django.contrib import admin

from .models import PointMembership


@admin.register(PointMembership)
class PointMembershipAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "point", "role", "created_at")
    list_filter = ("role", "point")
    raw_id_fields = ("user",)
