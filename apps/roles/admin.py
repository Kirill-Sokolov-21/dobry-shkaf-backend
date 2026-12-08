from django.contrib import admin

from .models import PointMembership


@admin.register(PointMembership)
class PointMembershipAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "point", "role", "created_at")
    list_filter = ("role", "point")
    raw_id_fields = ("user",)


from .models import RoleRequest  # noqa: E402


@admin.register(RoleRequest)
class RoleRequestAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "point", "role", "status", "created_at", "decided_by")
    list_filter = ("status", "role")
    raw_id_fields = ("user", "point", "decided_by")
