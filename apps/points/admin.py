from django.contrib import admin
from django.contrib.gis.admin import GISModelAdmin

from apps.roles.models import PointMembership

from .models import Point, PointSchedule


class PointScheduleInline(admin.TabularInline):
    model = PointSchedule
    extra = 0


class PointMembershipInline(admin.TabularInline):
    model = PointMembership
    extra = 0
    raw_id_fields = ("user",)


@admin.register(Point)
class PointAdmin(GISModelAdmin):
    list_display = ("id", "name", "city", "address", "exchange_formats", "has_ramp", "has_parking", "is_active")
    list_filter = ("city", "is_active", "has_ramp", "has_parking")
    search_fields = ("name", "city", "address")
    filter_horizontal = ("accepted_categories",)
    inlines = [PointScheduleInline, PointMembershipInline]
    gis_widget_kwargs = {"attrs": {"default_lon": 37.6173, "default_lat": 55.7558, "default_zoom": 10}}


from .models import PointFavorite  # noqa: E402


@admin.register(PointFavorite)
class PointFavoriteAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "point", "created_at")
    raw_id_fields = ("user", "point")
